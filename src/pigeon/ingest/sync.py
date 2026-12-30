import logging
from dataclasses import dataclass
from itertools import batched

import psycopg

from pigeon.ingest.gmail import Gmail, GmailMessage, HistoryExpired
from pigeon.ingest.headers import parse_headers

EXCLUDED_LABELS = {"DRAFT", "SPAM", "TRASH"}
COMMIT_EVERY = 50

log = logging.getLogger(__name__)


@dataclass
class SyncResult:
    account: str
    full: bool
    saved: int = 0
    removed: int = 0


def sync(conn: psycopg.Connection, gmail: Gmail) -> SyncResult:
    """Copy the inbox to Postgres, fetching only changes when possible."""
    # Read before listing messages, so the next sync catches anything that
    # changes while this one is running.
    account, latest = gmail.profile()
    row = conn.execute(
        "SELECT history_id, full_sync_started_at IS NOT NULL FROM accounts WHERE email = %s",
        (account,),
    ).fetchone()

    if row is None:
        _start_full_sync(conn, account, latest)
    else:
        history_id, full_sync_unfinished = row
        if not full_sync_unfinished:
            try:
                return _sync_changes(conn, gmail, account, history_id)
            except HistoryExpired:
                log.info("Gmail no longer has the changes since the last sync.")
                _start_full_sync(conn, account, latest)
    return _full_sync(conn, gmail, account)


def _sync_changes(
    conn: psycopg.Connection, gmail: Gmail, account: str, history_id: int
) -> SyncResult:
    changed, latest = gmail.changes_since(history_id)
    result = SyncResult(account, full=False)
    for message_id in sorted(changed):
        _refresh(conn, gmail, result, message_id)
    conn.execute(
        "UPDATE accounts SET history_id = %s WHERE email = %s", (latest, account)
    )
    conn.commit()
    return result


def _start_full_sync(conn: psycopg.Connection, account: str, history_id: int) -> None:
    conn.execute(
        """
        INSERT INTO accounts (email, history_id, full_sync_started_at)
        VALUES (%s, %s, clock_timestamp())
        ON CONFLICT (email) DO UPDATE SET
            history_id = excluded.history_id,
            full_sync_started_at = excluded.full_sync_started_at
        """,
        (account, history_id),
    )
    conn.commit()


def _full_sync(conn: psycopg.Connection, gmail: Gmail, account: str) -> SyncResult:
    result = SyncResult(account, full=True)
    listed = list(gmail.message_ids())
    done = _fetched_in_this_full_sync(conn, account)
    pending = [message_id for message_id in listed if message_id not in done]
    log.info("Fetching %d of %d messages.", len(pending), len(listed))

    fetched = 0
    for batch in batched(pending, COMMIT_EVERY):
        for message_id in batch:
            _refresh(conn, gmail, result, message_id)
        conn.commit()
        fetched += len(batch)
        log.info("Fetched %d of %d.", fetched, len(pending))

    result.removed += conn.execute(
        "DELETE FROM messages WHERE account = %s AND id <> ALL(%s)", (account, listed)
    ).rowcount
    conn.execute(
        "UPDATE accounts SET full_sync_started_at = NULL WHERE email = %s", (account,)
    )
    conn.commit()
    return result


def _fetched_in_this_full_sync(conn: psycopg.Connection, account: str) -> set[str]:
    rows = conn.execute(
        """
        SELECT id FROM messages JOIN accounts ON email = account
        WHERE account = %s AND fetched_at >= full_sync_started_at
        """,
        (account,),
    )
    return {message_id for (message_id,) in rows}


def _refresh(
    conn: psycopg.Connection, gmail: Gmail, result: SyncResult, message_id: str
) -> None:
    message = gmail.message(message_id)
    if message is None or EXCLUDED_LABELS & set(message.labels):
        result.removed += conn.execute(
            "DELETE FROM messages WHERE account = %s AND id = %s",
            (result.account, message_id),
        ).rowcount
    else:
        _save(conn, result.account, message)
        result.saved += 1


def _save(conn: psycopg.Connection, account: str, message: GmailMessage) -> None:
    headers = parse_headers(message.raw)
    # Gmail never changes a message's content, only its labels.
    conn.execute(
        """
        INSERT INTO messages (
            account, id, thread_id, received_at, subject, sender, recipients,
            labels, raw, fetched_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, clock_timestamp())
        ON CONFLICT (account, id) DO UPDATE SET
            labels = excluded.labels,
            fetched_at = excluded.fetched_at
        """,
        (
            account,
            message.id,
            message.thread_id,
            message.received_at,
            headers.subject,
            headers.sender,
            headers.recipients,
            message.labels,
            message.raw,
        ),
    )
