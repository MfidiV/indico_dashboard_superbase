"""Integration-test fixtures.

Tests run against a scratch PostgreSQL database, NEVER Supabase:
  * set TEST_DATABASE_URL to a throw-away database, or
  * `pip install pgserver` and a temporary local server is started.
"""

import os
import sys
import types
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "streamlit" not in sys.modules:
    try:
        import streamlit  # noqa: F401
    except ImportError:
            sys.modules["streamlit"] = types.SimpleNamespace(
            secrets={},
            cache_resource=lambda *a, **k: (lambda f: f),
        )

import database.connection as connection  # noqa: E402

_URL = {"value": None}
connection.get_autocommit_connection = lambda: psycopg.connect(
    _URL["value"], autocommit=True
)

from database import repository  # noqa: E402,F401  (binds patched fn)


@pytest.fixture(scope="session")
def db_url(tmp_path_factory):
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return

    try:
        import pgserver
    except ImportError:
        pytest.skip("Set TEST_DATABASE_URL or pip install pgserver")

    server = pgserver.get_server(tmp_path_factory.mktemp("pg"), cleanup_mode="stop")
    yield server.get_uri()
    server.cleanup()


@pytest.fixture(autouse=True)
def clean_db(db_url):
    _URL["value"] = db_url
    schema = (ROOT / "tests" / "schema_test.sql").read_text()
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        conn.execute(schema)
    yield
