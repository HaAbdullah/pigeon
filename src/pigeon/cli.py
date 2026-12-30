import argparse
import logging
import sys

import psycopg

from pigeon import config, db
from pigeon.ingest.auth import LoginRequired, load_credentials, login
from pigeon.ingest.gmail import Gmail
from pigeon.ingest.sync import sync


def run_login() -> None:
    if not config.CLIENT_SECRET_PATH.exists():
        sys.exit(f"Google client file not found: {config.CLIENT_SECRET_PATH}")
    credentials = login(config.CLIENT_SECRET_PATH, config.TOKEN_PATH)
    account, _ = Gmail.from_credentials(credentials).profile()
    print(f"Logged in as {account} with read-only access.")


def run_sync() -> None:
    try:
        gmail = Gmail.from_credentials(load_credentials(config.TOKEN_PATH))
    except LoginRequired as error:
        sys.exit(f"{error} Run: pigeon login")
    try:
        conn = db.connect(config.DATABASE_URL)
    except psycopg.OperationalError as error:
        sys.exit(f"Can't connect to Postgres. Run: docker compose up -d\n{error}")
    with conn:
        result = sync(conn, gmail)
    kind = "Full sync" if result.full else "Changes only"
    print(f"{result.account}: {kind}. {result.saved} saved, {result.removed} removed.")


COMMANDS = {"login": run_login, "sync": run_sync}


def main() -> None:
    parser = argparse.ArgumentParser(prog="pigeon")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login", help="sign in to Gmail with read-only access")
    commands.add_parser("sync", help="copy new and changed emails to Postgres")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("pigeon").setLevel(logging.INFO)
    COMMANDS[args.command]()
