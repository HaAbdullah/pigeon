import psycopg

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    email text PRIMARY KEY,
    history_id bigint NOT NULL,
    full_sync_started_at timestamptz
);

CREATE TABLE IF NOT EXISTS messages (
    account text NOT NULL REFERENCES accounts (email),
    id text NOT NULL,
    thread_id text NOT NULL,
    received_at timestamptz NOT NULL,
    subject text NOT NULL,
    sender text NOT NULL,
    recipients text NOT NULL,
    labels text[] NOT NULL,
    raw bytea NOT NULL,
    fetched_at timestamptz NOT NULL,
    PRIMARY KEY (account, id)
);

CREATE INDEX IF NOT EXISTS messages_thread ON messages (account, thread_id);
"""


def connect(url: str) -> psycopg.Connection:
    conn = psycopg.connect(url, connect_timeout=5)
    conn.execute(SCHEMA)
    conn.commit()
    return conn
