import logging
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime

import psycopg
import pytest

from pigeon.ingest import sync as sync_module
from pigeon.ingest.gmail import GmailMessage, HistoryExpired
from pigeon.ingest.sync import SyncResult, sync

ACCOUNT = "me@example.com"


class ConnectionLost(Exception):
    pass


class FakeGmail:
    """An inbox in memory that keeps a change history like Gmail does."""

    def __init__(self, account: str = ACCOUNT) -> None:
        self.account = account
        self.messages: dict[str, GmailMessage] = {}
        self.history: list[str] = []
        self.oldest_history_id = 0
        self.fetched: list[str] = []
        self.fail_after: int | None = None

    def deliver(self, message_id: str, *labels: str, subject: str = "Hello") -> None:
        raw = f"From: ana@example.com\r\nSubject: {subject}\r\n\r\nSecret body".encode()
        self.messages[message_id] = GmailMessage(
            message_id,
            f"thread-{message_id}",
            list(labels or ("INBOX",)),
            datetime(2026, 1, 1, tzinfo=UTC),
            raw,
        )
        self.history.append(message_id)

    def relabel(self, message_id: str, *labels: str) -> None:
        self.messages[message_id] = replace(
            self.messages[message_id], labels=list(labels)
        )
        self.history.append(message_id)

    def delete(self, message_id: str) -> None:
        del self.messages[message_id]
        self.history.append(message_id)

    def profile(self) -> tuple[str, int]:
        return self.account, len(self.history)

    def message_ids(self) -> Iterator[str]:
        for message in list(self.messages.values()):
            if not {"SPAM", "TRASH"} & set(message.labels):
                yield message.id

    def changes_since(self, history_id: int) -> tuple[set[str], int]:
        if history_id < self.oldest_history_id:
            raise HistoryExpired
        return set(self.history[history_id:]), len(self.history)

    def message(self, message_id: str) -> GmailMessage | None:
        if self.fail_after is not None and len(self.fetched) >= self.fail_after:
            raise ConnectionLost
        self.fetched.append(message_id)
        return self.messages.get(message_id)


def stored(conn: psycopg.Connection, account: str = ACCOUNT) -> dict[str, list[str]]:
    rows = conn.execute(
        "SELECT id, labels FROM messages WHERE account = %s", (account,)
    )
    return dict(rows.fetchall())


def test_first_sync_saves_every_message(conn: psycopg.Connection) -> None:
    gmail = FakeGmail()
    gmail.deliver("a", "INBOX", "UNREAD", subject="Launch date")
    gmail.deliver("b")

    assert sync(conn, gmail) == SyncResult(ACCOUNT, full=True, saved=2)
    assert stored(conn) == {"a": ["INBOX", "UNREAD"], "b": ["INBOX"]}
    row = conn.execute(
        "SELECT thread_id, received_at, subject, sender, raw FROM messages WHERE id = 'a'"
    ).fetchone()
    assert row == (
        "thread-a",
        datetime(2026, 1, 1, tzinfo=UTC),
        "Launch date",
        "ana@example.com",
        gmail.messages["a"].raw,
    )


def test_empty_inbox(conn: psycopg.Connection) -> None:
    assert sync(conn, FakeGmail()) == SyncResult(ACCOUNT, full=True)


def test_second_sync_fetches_only_changes(conn: psycopg.Connection) -> None:
    gmail = FakeGmail()
    for message_id in ("kept", "read", "deleted", "trashed"):
        gmail.deliver(message_id, "INBOX", "UNREAD")
    sync(conn, gmail)

    gmail.fetched.clear()
    gmail.deliver("new")
    gmail.relabel("read", "INBOX")
    gmail.delete("deleted")
    gmail.relabel("trashed", "TRASH")

    assert sync(conn, gmail) == SyncResult(ACCOUNT, full=False, saved=2, removed=2)
    assert sorted(gmail.fetched) == ["deleted", "new", "read", "trashed"]
    assert stored(conn) == {
        "kept": ["INBOX", "UNREAD"],
        "read": ["INBOX"],
        "new": ["INBOX"],
    }


def test_changes_are_fetched_only_once(conn: psycopg.Connection) -> None:
    gmail = FakeGmail()
    sync(conn, gmail)
    gmail.deliver("a")
    sync(conn, gmail)
    gmail.fetched.clear()

    assert sync(conn, gmail) == SyncResult(ACCOUNT, full=False)
    assert gmail.fetched == []


def test_sync_with_no_changes_fetches_nothing(conn: psycopg.Connection) -> None:
    gmail = FakeGmail()
    gmail.deliver("a")
    sync(conn, gmail)
    gmail.fetched.clear()

    assert sync(conn, gmail) == SyncResult(ACCOUNT, full=False)
    assert gmail.fetched == []


@pytest.mark.parametrize("label", ["DRAFT", "SPAM", "TRASH"])
def test_unwanted_mail_is_never_saved(conn: psycopg.Connection, label: str) -> None:
    gmail = FakeGmail()
    gmail.deliver("first", label)
    sync(conn, gmail)
    gmail.deliver("second", label)
    sync(conn, gmail)
    assert stored(conn) == {}


def test_message_restored_from_trash_comes_back(conn: psycopg.Connection) -> None:
    gmail = FakeGmail()
    gmail.deliver("a", "TRASH")
    sync(conn, gmail)
    gmail.relabel("a", "INBOX")
    sync(conn, gmail)
    assert stored(conn) == {"a": ["INBOX"]}


def test_expired_history_falls_back_to_full_sync(conn: psycopg.Connection) -> None:
    gmail = FakeGmail()
    gmail.deliver("read", "INBOX", "UNREAD")
    gmail.deliver("deleted")
    sync(conn, gmail)

    gmail.relabel("read", "INBOX")
    gmail.delete("deleted")
    gmail.deliver("new")
    gmail.oldest_history_id = len(gmail.history)

    assert sync(conn, gmail) == SyncResult(ACCOUNT, full=True, saved=2, removed=1)
    assert stored(conn) == {"read": ["INBOX"], "new": ["INBOX"]}
    assert sync(conn, gmail) == SyncResult(ACCOUNT, full=False)


def test_interrupted_full_sync_resumes(
    conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sync_module, "COMMIT_EVERY", 2)
    gmail = FakeGmail()
    for message_id in "abcde":
        gmail.deliver(message_id, "INBOX", "UNREAD")

    gmail.fail_after = 3
    with pytest.raises(ConnectionLost):
        sync(conn, gmail)
    conn.rollback()
    assert set(stored(conn)) == {"a", "b"}

    gmail.relabel("a", "INBOX")
    gmail.fail_after = None
    gmail.fetched.clear()
    assert sync(conn, gmail) == SyncResult(ACCOUNT, full=True, saved=3)
    assert gmail.fetched == ["c", "d", "e"]

    # The label change made between the two attempts must not be lost.
    sync(conn, gmail)
    assert stored(conn)["a"] == ["INBOX"]


def test_failed_change_sync_is_retried_in_full(conn: psycopg.Connection) -> None:
    gmail = FakeGmail()
    gmail.deliver("a")
    sync(conn, gmail)

    gmail.deliver("b")
    gmail.deliver("c")
    gmail.fail_after = len(gmail.fetched) + 1
    with pytest.raises(ConnectionLost):
        sync(conn, gmail)
    conn.rollback()
    assert set(stored(conn)) == {"a"}

    gmail.fail_after = None
    assert sync(conn, gmail) == SyncResult(ACCOUNT, full=False, saved=2)
    assert set(stored(conn)) == {"a", "b", "c"}


def test_message_arriving_during_full_sync_is_caught_next_time(
    conn: psycopg.Connection,
) -> None:
    class BusyGmail(FakeGmail):
        def message_ids(self) -> Iterator[str]:
            yield from list(super().message_ids())
            if "late" not in self.messages:
                self.deliver("late")

    gmail = BusyGmail()
    gmail.deliver("a")
    sync(conn, gmail)
    assert set(stored(conn)) == {"a"}
    sync(conn, gmail)
    assert set(stored(conn)) == {"a", "late"}


def test_accounts_are_kept_apart(conn: psycopg.Connection) -> None:
    mine, other = FakeGmail(), FakeGmail("other@example.com")
    mine.deliver("a")
    other.deliver("a", "SENT")
    sync(conn, mine)
    sync(conn, other)
    mine.delete("a")
    sync(conn, mine)
    assert stored(conn) == {}
    assert stored(conn, "other@example.com") == {"a": ["SENT"]}


def test_logs_contain_no_email_content(
    conn: psycopg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    gmail = FakeGmail()
    gmail.deliver("a", subject="Private subject")
    sync(conn, gmail)
    assert "Fetched 1 of 1." in caplog.text
    assert "Private subject" not in caplog.text
    assert "Secret body" not in caplog.text
