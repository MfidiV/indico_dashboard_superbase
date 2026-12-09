
import streamlit as st
import psycopg


def get_connection():
    """Create a PostgreSQL database connection."""

    config = st.secrets["database"]

    return psycopg.connect(
        host=config["host"],
        port=config["port"],
        dbname=config["dbname"],
        user=config["user"],
        password=config["password"],
        sslmode=config.get("sslmode", "require"),
        connect_timeout=10,
    )


def test_connection():
    """Check whether the database is reachable."""

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT version();")
                result = cursor.fetchone()

        return True, result[0]

    except Exception as exc:
        return False, str(exc)
