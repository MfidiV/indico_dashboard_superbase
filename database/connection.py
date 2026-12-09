import time
from contextlib import contextmanager

import streamlit as st
from psycopg_pool import ConnectionPool

# A pooled connection is only health-checked if it has been idle longer
# than this. Each check costs one network round trip to the database.
IDLE_CHECK_SECONDS = 20

_last_used: dict[int, float] = {}


def _check(conn) -> None:
    last = _last_used.get(id(conn))

    if last is None or time.monotonic() - last > IDLE_CHECK_SECONDS:
        ConnectionPool.check_connection(conn)


def make_pool(config) -> ConnectionPool:
    """Build a connection pool from a [database] config mapping."""
    return ConnectionPool(
        kwargs={
            "host": config["host"],
            "port": config["port"],
            "dbname": config["dbname"],
            "user": config["user"],
            "password": config["password"],
            "sslmode": config.get("sslmode", "require"),
            "connect_timeout": 10,
            # Required when using Supabase's transaction pooler (6543);
            # harmless otherwise.
            "prepare_threshold": None,
            # Detect silently dropped connections.
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 3,
        },
        min_size=1,
        max_size=int(config.get("pool_size", 10)),
        max_idle=300,
        max_lifetime=1800,
        check=_check,
        open=True,
    )


@st.cache_resource(show_spinner=False)
def _get_pool() -> ConnectionPool:
    # One pool per server process, shared by every user session.
    return make_pool(st.secrets["database"])


@contextmanager
def get_connection():
    """Borrow a pooled connection for a TRANSACTION (writes).

    The transaction commits on success and rolls back on error.
    """
    with _get_pool().connection() as conn:
        try:
            yield conn
        finally:
            _last_used[id(conn)] = time.monotonic()


@contextmanager
def get_autocommit_connection():
    """Borrow a pooled connection in autocommit mode.

    Use for single-statement reads and for independent inserts. It avoids
    the extra BEGIN/COMMIT round trips of a transaction, which matters
    when the database is far away.
    """
    with _get_pool().connection() as conn:
        conn.autocommit = True
        try:
            yield conn
        finally:
            conn.autocommit = False
            _last_used[id(conn)] = time.monotonic()


def test_connection():
    """Check whether the database is reachable."""

    try:
        with get_autocommit_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT version();")
                result = cursor.fetchone()

        return True, result[0]

    except Exception as exc:
        return False, str(exc)