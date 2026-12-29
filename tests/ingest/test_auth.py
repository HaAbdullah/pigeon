import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials

from pigeon.ingest.auth import SCOPES, LoginRequired, load_credentials


def write_token(path: Path, expires_in: timedelta) -> None:
    expiry = datetime.now(UTC) + expires_in
    token = {
        "token": "made-up",
        "refresh_token": "made-up",
        "client_id": "made-up",
        "client_secret": "made-up",
        "expiry": expiry.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    path.write_text(json.dumps(token), encoding="utf-8")


def test_only_asks_for_read_only_access() -> None:
    assert SCOPES == ["https://www.googleapis.com/auth/gmail.readonly"]


def test_missing_token_needs_login(tmp_path: Path) -> None:
    with pytest.raises(LoginRequired):
        load_credentials(tmp_path / "token.json")


def test_valid_token_is_used_without_refreshing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "token.json"
    write_token(path, timedelta(hours=1))
    monkeypatch.setattr(Credentials, "refresh", lambda *_: pytest.fail("refreshed"))
    assert load_credentials(path).token == "made-up"


def test_refreshed_token_is_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refresh(credentials: Credentials, _: object) -> None:
        credentials.token = "new"

    path = tmp_path / "token.json"
    write_token(path, timedelta(hours=-1))
    monkeypatch.setattr(Credentials, "refresh", refresh)
    load_credentials(path)
    assert json.loads(path.read_text(encoding="utf-8"))["token"] == "new"


def test_rejected_refresh_needs_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refresh(credentials: Credentials, _: object) -> None:
        raise RefreshError("expired")

    path = tmp_path / "token.json"
    write_token(path, timedelta(hours=-1))
    monkeypatch.setattr(Credentials, "refresh", refresh)
    with pytest.raises(LoginRequired):
        load_credentials(path)
