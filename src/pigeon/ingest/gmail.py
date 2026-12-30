import base64
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource, build
from googleapiclient.errors import HttpError

RETRIES = 6
PAGE_SIZE = 500


class HistoryExpired(Exception):
    pass


@dataclass(frozen=True)
class GmailMessage:
    id: str
    thread_id: str
    labels: list[str]
    received_at: datetime
    raw: bytes


class Gmail:
    """Read-only access to one Gmail inbox."""

    def __init__(self, service: Resource) -> None:
        self._users = service.users()

    @classmethod
    def from_credentials(cls, credentials: Credentials) -> "Gmail":
        return cls(build("gmail", "v1", credentials=credentials, cache_discovery=False))

    def profile(self) -> tuple[str, int]:
        """Return the account's address and its latest history ID."""
        profile = self._users.getProfile(userId="me").execute(num_retries=RETRIES)
        return profile["emailAddress"], int(profile["historyId"])

    def message_ids(self) -> Iterator[str]:
        """List every message except spam and trash, which Gmail leaves out."""
        messages = self._users.messages()
        request = messages.list(userId="me", maxResults=PAGE_SIZE)
        while request is not None:
            page = request.execute(num_retries=RETRIES)
            for message in page.get("messages", []):
                yield message["id"]
            request = messages.list_next(request, page)

    def changes_since(self, history_id: int) -> tuple[set[str], int]:
        """Return the IDs of changed messages and the new latest history ID."""
        history = self._users.history()
        request = history.list(
            userId="me", startHistoryId=str(history_id), maxResults=PAGE_SIZE
        )
        changed: set[str] = set()
        latest = history_id
        while request is not None:
            try:
                page = request.execute(num_retries=RETRIES)
            except HttpError as error:
                if error.resp.status == 404:
                    raise HistoryExpired from error
                raise
            for record in page.get("history", []):
                changed |= _changed_ids(record)
            latest = int(page["historyId"])
            request = history.list_next(request, page)
        return changed, latest

    def message(self, message_id: str) -> GmailMessage | None:
        """Fetch one message, or None if it no longer exists."""
        request = self._users.messages().get(userId="me", id=message_id, format="raw")
        try:
            message = request.execute(num_retries=RETRIES)
        except HttpError as error:
            if error.resp.status == 404:
                return None
            raise
        return GmailMessage(
            id=message["id"],
            thread_id=message["threadId"],
            labels=message.get("labelIds", []),
            received_at=datetime.fromtimestamp(
                int(message["internalDate"]) / 1000, UTC
            ),
            raw=base64.urlsafe_b64decode(message["raw"]),
        )


def _changed_ids(record: dict) -> set[str]:
    kinds = ("messagesAdded", "messagesDeleted", "labelsAdded", "labelsRemoved")
    return {
        change["message"]["id"] for kind in kinds for change in record.get(kind, [])
    }
