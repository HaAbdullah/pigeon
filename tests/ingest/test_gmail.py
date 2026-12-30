import base64
import json
from datetime import UTC, datetime

import pytest
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import HttpMockSequence

from pigeon.ingest.gmail import Gmail, HistoryExpired

Response = tuple[int, dict]


def gmail_replying(*responses: Response) -> tuple[Gmail, HttpMockSequence]:
    http = HttpMockSequence(
        [({"status": str(status)}, json.dumps(body)) for status, body in responses]
    )
    return Gmail(build("gmail", "v1", http=http, cache_discovery=False)), http


def requested_urls(http: HttpMockSequence) -> list[str]:
    return [request[0] for request in http.request_sequence]


def test_profile() -> None:
    gmail, _ = gmail_replying(
        (200, {"emailAddress": "me@example.com", "historyId": "42"})
    )
    assert gmail.profile() == ("me@example.com", 42)


def test_message_ids_follows_pages() -> None:
    gmail, http = gmail_replying(
        (200, {"messages": [{"id": "a"}, {"id": "b"}], "nextPageToken": "next"}),
        (200, {"messages": [{"id": "c"}]}),
    )
    assert list(gmail.message_ids()) == ["a", "b", "c"]
    assert "pageToken=next" in requested_urls(http)[1]


def test_message_ids_of_empty_inbox() -> None:
    gmail, _ = gmail_replying((200, {"resultSizeEstimate": 0}))
    assert list(gmail.message_ids()) == []


def test_changes_since_collects_every_kind_of_change() -> None:
    gmail, http = gmail_replying(
        (
            200,
            {
                "history": [
                    {"id": "11", "messagesAdded": [{"message": {"id": "added"}}]},
                    {"id": "12", "messagesDeleted": [{"message": {"id": "deleted"}}]},
                ],
                "nextPageToken": "next",
                "historyId": "20",
            },
        ),
        (
            200,
            {
                "history": [
                    {"id": "13", "labelsAdded": [{"message": {"id": "labelled"}}]},
                    {"id": "14", "labelsRemoved": [{"message": {"id": "unlabelled"}}]},
                    {"id": "15", "messages": [{"id": "ignored"}]},
                ],
                "historyId": "21",
            },
        ),
    )
    changed, latest = gmail.changes_since(10)
    assert changed == {"added", "deleted", "labelled", "unlabelled"}
    assert latest == 21
    assert "startHistoryId=10" in requested_urls(http)[0]


def test_changes_since_with_no_changes() -> None:
    gmail, _ = gmail_replying((200, {"historyId": "10"}))
    assert gmail.changes_since(10) == (set(), 10)


def test_expired_history() -> None:
    gmail, _ = gmail_replying((404, {"error": {"code": 404}}))
    with pytest.raises(HistoryExpired):
        gmail.changes_since(1)


def test_message_decodes_raw_content() -> None:
    raw = b"Subject: Hi\r\n\r\n\xfb\xff\xfe"
    gmail, http = gmail_replying(
        (
            200,
            {
                "id": "a",
                "threadId": "t",
                "labelIds": ["INBOX"],
                "internalDate": "1767225600000",
                "raw": base64.urlsafe_b64encode(raw).decode(),
            },
        )
    )
    message = gmail.message("a")
    assert message is not None
    assert message.raw == raw
    assert message.thread_id == "t"
    assert message.labels == ["INBOX"]
    assert message.received_at == datetime(2026, 1, 1, tzinfo=UTC)
    assert "format=raw" in requested_urls(http)[0]


def test_deleted_message_is_none() -> None:
    gmail, _ = gmail_replying((404, {"error": {"code": 404}}))
    assert gmail.message("gone") is None


def test_other_errors_are_not_hidden() -> None:
    gmail, _ = gmail_replying((401, {"error": {"code": 401}}))
    with pytest.raises(HttpError):
        gmail.message("a")
