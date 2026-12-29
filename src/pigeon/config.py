import os
from pathlib import Path

DATABASE_URL = os.environ.get(
    "PIGEON_DATABASE_URL", "postgresql://pigeon@127.0.0.1:5432/pigeon"
)
CLIENT_SECRET_PATH = Path(os.environ.get("PIGEON_CLIENT_SECRET", "client_secret.json"))
TOKEN_PATH = Path(os.environ.get("PIGEON_TOKEN", "token.json"))
