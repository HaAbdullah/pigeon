from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from pigeon import config, db

TEST_DATABASE = "pigeon_test"


@pytest.fixture(scope="session")
def database_url() -> str:
    admin_url = make_conninfo(config.DATABASE_URL, dbname="postgres", connect_timeout=5)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {TEST_DATABASE}")
    return make_conninfo(config.DATABASE_URL, dbname=TEST_DATABASE)


@pytest.fixture
def conn(database_url: str) -> Iterator[psycopg.Connection]:
    with db.connect(database_url) as connection:
        connection.execute("TRUNCATE accounts CASCADE")
        connection.commit()
        yield connection
