from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


class LoginRequired(Exception):
    pass


def login(client_secret_path: Path, token_path: Path) -> Credentials:
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_path), SCOPES)
    credentials = flow.run_local_server(port=0)
    token_path.write_text(credentials.to_json(), encoding="utf-8")
    return credentials


def load_credentials(token_path: Path) -> Credentials:
    if not token_path.exists():
        raise LoginRequired("Not logged in to Gmail.")
    credentials = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not credentials.valid:
        try:
            credentials.refresh(Request())
        except RefreshError as error:
            raise LoginRequired("The Gmail login has expired.") from error
        token_path.write_text(credentials.to_json(), encoding="utf-8")
    return credentials
