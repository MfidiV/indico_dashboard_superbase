"""Supabase/PostgreSQL repository for the Indico dashboard.

This module is the persistence layer for events, participants, assessment
results and synchronisation status. It deliberately returns the same
plain-Python structures used by the Streamlit application.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any, Iterable

import pandas as pd
from psycopg.types.json import Jsonb

from database.connection import get_autocommit_connection, get_connection


# ---------------------------------------------------------------------------
# Value conversion
# ---------------------------------------------------------------------------

def _clean_value(value: Any) -> Any:
    """Convert pandas/numpy values into values psycopg can safely store."""
    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if hasattr(value, "item") and callable(value.item):
        try:
            value = value.item()
        except (ValueError, TypeError):
            pass

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, float) and not math.isfinite(value):
        return None

    if isinstance(value, dict):
        return {str(k): _clean_value(v) for k, v in value.items()}

    if isinstance(value, (list, tuple, set)):
        return [_clean_value(v) for v in value]

    if isinstance(value, (str, int, float, bool)):
        return value

    return str(value)


def _clean_row(row: Any) -> dict[str, Any]:
    """Return a clean dictionary from a dict or pandas Series."""
    if isinstance(row, pd.Series):
        row = row.to_dict()
    if not isinstance(row, dict):
        raise TypeError("Participant rows must be dictionaries or pandas Series.")
    return {str(key): _clean_value(value) for key, value in row.items()}


def _event_values(event: dict[str, Any]) -> tuple:
    """Extract the fields required by the events table."""
    event_id = event.get("event_id", event.get("indico_event_id"))
    form_id = event.get("form_id", event.get("indico_form_id"))

    if event_id is None or form_id is None:
        raise ValueError("Event must contain event_id and form_id.")

    configuration = event.get("configuration") or {}
    return (
        int(event_id),
        int(form_id),
        str(event.get("name") or event.get("event_name") or f"Event {event_id}"),
        Jsonb(_clean_value(configuration)),
    )


def get_database_event_id(event: dict[str, Any]) -> int | None:
    """Return the internal events.id for an Indico event/form pair."""
    event_id = event.get("event_id", event.get("indico_event_id"))
    form_id = event.get("form_id", event.get("indico_form_id"))

    if event_id is None or form_id is None:
        return None

    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id
                FROM public.events
                WHERE indico_event_id = %s AND indico_form_id = %s
                """,
                (int(event_id), int(form_id)),
            )
            row = cur.fetchone()

    return row[0] if row else None


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

def load_events() -> list[dict[str, Any]]:
    """Load active events in the dashboard's expected event-dictionary shape."""
    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT indico_event_id, indico_form_id, event_name,
                       configuration
                FROM public.events
                WHERE is_active = TRUE
                ORDER BY created_at, id
                """
            )
            rows = cur.fetchall()

    events = []
    for event_id, form_id, name, configuration in rows:
        item = {
            "name": name,
            "event_id": int(event_id),
            "form_id": int(form_id),
        }
        if configuration:
            item["configuration"] = configuration
        events.append(item)

    return events


def save_event(event: dict[str, Any]) -> int:
    """Insert or update an event and return its internal database ID."""
    event_id, form_id, name, configuration = _event_values(event)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.events
                    (indico_event_id, indico_form_id, event_name,
                     configuration, is_active)
                VALUES (%s, %s, %s, %s, TRUE)
                ON CONFLICT (indico_event_id, indico_form_id)
                DO UPDATE SET
                    event_name = EXCLUDED.event_name,
                    configuration = EXCLUDED.configuration,
                    is_active = TRUE,
                    updated_at = NOW()
                RETURNING id
                """,
                (event_id, form_id, name, configuration),
            )
            database_id = cur.fetchone()[0]

    return database_id


def save_events(events: Iterable[dict[str, Any]]) -> None:
    """Upsert the supplied event list and deactivate events omitted from it."""
    events = list(events)
    active_pairs = []

    for event in events:
        event_id, form_id, _, _ = _event_values(event)
        save_event(event)
        active_pairs.append((event_id, form_id))

    with get_connection() as conn:
        with conn.cursor() as cur:
            if not active_pairs:
                cur.execute(
                    "UPDATE public.events SET is_active = FALSE, updated_at = NOW()"
                )
            else:
                cur.execute(
                    """
                    UPDATE public.events
                    SET is_active = FALSE, updated_at = NOW()
                    WHERE NOT (
                        indico_event_id = ANY(%s)
                        AND indico_form_id = ANY(%s)
                    )
                    """,
                    (
                        [pair[0] for pair in active_pairs],
                        [pair[1] for pair in active_pairs],
                    ),
                )


def deactivate_event(event: dict[str, Any]) -> None:
    """Mark an event inactive without deleting its participants or history."""
    event_id = event.get("event_id", event.get("indico_event_id"))
    form_id = event.get("form_id", event.get("indico_form_id"))

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.events
                SET is_active = FALSE, updated_at = NOW()
                WHERE indico_event_id = %s AND indico_form_id = %s
                """,
                (int(event_id), int(form_id)),
            )


# ---------------------------------------------------------------------------
# Participants and assessment results
# ---------------------------------------------------------------------------

def load_participants(event: dict[str, Any]) -> list[dict[str, Any]]:
    """Load participant rows, merging Indico fields with assessment fields."""
    database_event_id = get_database_event_id(event)
    if database_event_id is None:
        return []

    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    p.indico_registration_id,
                    p.full_name,
                    p.email,
                    p.institution,
                    p.registration_status,
                    p.registration_data,
                    a.review_status,
                    a.score
                FROM public.participants AS p
                LEFT JOIN public.assessment_results AS a
                    ON a.participant_id = p.id
                WHERE p.event_id = %s
                ORDER BY p.created_at, p.id
                """,
                (database_event_id,),
            )
            rows = cur.fetchall()

    participants = []
    for (
        registration_id,
        full_name,
        email,
        institution,
        registration_status,
        registration_data,
        review_status,
        score,
    ) in rows:
        item = dict(registration_data or {})
        item["ID"] = str(registration_id)
        item["Name"] = full_name or item.get("Name", "")
        item["Email Address"] = email or item.get("Email Address", "")
        item["University/Institute"] = institution or item.get(
            "University/Institute", ""
        )
        item["Status"] = registration_status or item.get("Status", "")
        item["Review Status"] = review_status or item.get("Review Status", "")
        item["Score"] = "" if score is None else str(score)
        participants.append(item)

    return participants


def save_participants(
    event: dict[str, Any],
    participants: Iterable[dict[str, Any] | pd.Series],
) -> int:
    """Upsert participants and assessment fields for one event.

    Existing assessment review status and score are preserved when the
    incoming row does not contain a replacement value.

    Rows are sent in two batched statements (pipelined by psycopg), not
    one network round trip per participant.
    """
    database_event_id = save_event(event)

    participant_params = []
    assessment_params = []

    for raw_row in participants:
        row = _clean_row(raw_row)
        registration_id = row.get("ID")
        if registration_id in (None, ""):
            continue

        registration_id = str(registration_id)

        score = None
        raw_score = row.get("Score")
        if raw_score not in (None, ""):
            try:
                score = float(raw_score)
            except (TypeError, ValueError):
                score = None

        participant_params.append((
            database_event_id,
            registration_id,
            str(row.get("Name") or ""),
            str(row.get("Email Address") or ""),
            str(row.get("University/Institute") or ""),
            str(row.get("Status") or ""),
            Jsonb(row),
        ))
        assessment_params.append((
            str(row.get("Review Status") or ""),
            score,
            database_event_id,
            registration_id,
        ))

    if not participant_params:
        return 0

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO public.participants
                    (event_id, indico_registration_id, full_name, email,
                     institution, registration_status, registration_data,
                     synced_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (event_id, indico_registration_id)
                DO UPDATE SET
                    full_name = EXCLUDED.full_name,
                    email = EXCLUDED.email,
                    institution = EXCLUDED.institution,
                    registration_status = EXCLUDED.registration_status,
                    registration_data = EXCLUDED.registration_data,
                    synced_at = NOW(),
                    updated_at = NOW()
                """,
                participant_params,
            )

            cur.executemany(
                """
                INSERT INTO public.assessment_results
                    (participant_id, review_status, score, assessment_data)
                SELECT p.id, %s::text, %s::numeric, '{}'::jsonb
                FROM public.participants AS p
                WHERE p.event_id = %s AND p.indico_registration_id = %s
                ON CONFLICT (participant_id)
                DO UPDATE SET
                    review_status = COALESCE(
                        NULLIF(EXCLUDED.review_status, ''),
                        public.assessment_results.review_status
                    ),
                    score = COALESCE(
                        EXCLUDED.score,
                        public.assessment_results.score
                    ),
                    updated_at = NOW()
                """,
                assessment_params,
            )

    return len(participant_params)


def save_assessment_fields(
    event: dict[str, Any],
    registration_id: str | int,
    review_status: str | None = None,
    score: Any = None,
    assessment_data: dict[str, Any] | None = None,
) -> bool:
    """Update assessment fields for one participant."""
    database_event_id = get_database_event_id(event)
    if database_event_id is None:
        return False

    clean_score = _clean_value(score)
    if clean_score not in (None, ""):
        try:
            clean_score = float(clean_score)
        except (TypeError, ValueError):
            clean_score = None
    else:
        clean_score = None

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id
                FROM public.participants
                WHERE event_id = %s AND indico_registration_id = %s
                """,
                (database_event_id, str(registration_id)),
            )
            participant = cur.fetchone()
            if not participant:
                return False

            cur.execute(
                """
                INSERT INTO public.assessment_results
                    (participant_id, review_status, score, assessment_data)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (participant_id)
                DO UPDATE SET
                    review_status = COALESCE(
                        EXCLUDED.review_status,
                        public.assessment_results.review_status
                    ),
                    score = COALESCE(
                        EXCLUDED.score,
                        public.assessment_results.score
                    ),
                    assessment_data = CASE
                        WHEN EXCLUDED.assessment_data = '{}'::jsonb
                        THEN public.assessment_results.assessment_data
                        ELSE EXCLUDED.assessment_data
                    END,
                    updated_at = NOW()
                """,
                (
                    participant[0],
                    review_status,
                    clean_score,
                    Jsonb(_clean_value(assessment_data or {})),
                ),
            )

    return True


# ---------------------------------------------------------------------------
# Synchronisation status
# ---------------------------------------------------------------------------

def load_sync_status(event: dict[str, Any] | None = None):
    """Load sync status for one event or all events.

    One-event form returns a dictionary; all-events form returns a dictionary
    keyed by '<indico_event_id>_<indico_form_id>'.
    """
    sql = """
        SELECT e.indico_event_id, e.indico_form_id,
               s.last_synced_at, s.new_count, s.refreshed_count,
               s.failed_count, s.is_full_sync, s.error
        FROM public.events AS e
        LEFT JOIN public.sync_status AS s ON s.event_id = e.id
    """
    params = ()

    if event is not None:
        sql += """
            WHERE e.indico_event_id = %s AND e.indico_form_id = %s
        """
        params = (
            int(event.get("event_id", event.get("indico_event_id"))),
            int(event.get("form_id", event.get("indico_form_id"))),
        )

    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

    result = {}
    for event_id, form_id, synced_at, new, refreshed, failed, full, error in rows:
        key = f"{event_id}_{form_id}"
        result[key] = {
            "time": synced_at.isoformat() if synced_at else None,
            "new": int(new or 0),
            "refreshed": int(refreshed or 0),
            "failed": int(failed or 0),
            "full": bool(full),
            "error": error,
        }

    if event is not None:
        key = (
            f"{event.get('event_id', event.get('indico_event_id'))}_"
            f"{event.get('form_id', event.get('indico_form_id'))}"
        )
        return result.get(key, {})

    return result


def load_all_sync_status() -> dict[str, dict[str, Any]]:
    """Compatibility helper for callers that need every event's status."""
    return load_sync_status()


def save_sync_status(event: dict[str, Any], status: dict[str, Any]) -> None:
    """Insert or update the latest sync result for an event."""
    database_event_id = save_event(event)

    synced_at = status.get("time") or status.get("last_synced_at")
    if isinstance(synced_at, str):
        try:
            synced_at = datetime.fromisoformat(synced_at.replace("Z", "+00:00"))
        except ValueError:
            synced_at = datetime.now(timezone.utc)
    if synced_at is None:
        synced_at = datetime.now(timezone.utc)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.sync_status
                    (event_id, last_synced_at, new_count, refreshed_count,
                     failed_count, is_full_sync, error, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (event_id)
                DO UPDATE SET
                    last_synced_at = EXCLUDED.last_synced_at,
                    new_count = EXCLUDED.new_count,
                    refreshed_count = EXCLUDED.refreshed_count,
                    failed_count = EXCLUDED.failed_count,
                    is_full_sync = EXCLUDED.is_full_sync,
                    error = EXCLUDED.error,
                    updated_at = NOW()
                """,
                (
                    database_event_id,
                    synced_at,
                    int(status.get("new", status.get("new_count", 0)) or 0),
                    int(status.get("refreshed", status.get("refreshed_count", 0)) or 0),
                    int(status.get("failed", status.get("failed_count", 0)) or 0),
                    bool(status.get("full", status.get("is_full_sync", False))),
                    status.get("error"),
                ),
            )


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def load_users() -> dict[str, dict[str, Any]]:
    """Load all user accounts as ``{username: record}``.

    The record keys match the legacy users.json layout so the existing
    authentication code keeps working unchanged. ``totp_secret`` and
    ``temp_expires`` are only present when they have a value.
    """
    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT username, password_hash, salt, role, location,
                       totp_secret_encrypted, totp_enrolled,
                       last_totp_step, fails, locked_until,
                       must_change_password, temp_expires, is_active
                FROM public.users
                ORDER BY id
                """
            )
            rows = cur.fetchall()

    users: dict[str, dict[str, Any]] = {}
    for (
        username, pw_hash, salt, role, location, totp_secret,
        totp_enrolled, last_step, fails, locked_until,
        must_change, temp_expires, is_active,
    ) in rows:
        user: dict[str, Any] = {
            "role": role,
            "location": location,
            "salt": salt,
            "pw_hash": pw_hash,
            "totp_enrolled": bool(totp_enrolled),
            "last_totp_step": int(last_step or 0),
            "fails": int(fails or 0),
            "locked_until": float(locked_until or 0),
            "must_change_password": bool(must_change),
            "is_active": bool(is_active),
        }
        if totp_secret:
            user["totp_secret"] = totp_secret
        if temp_expires is not None:
            user["temp_expires"] = float(temp_expires)
        users[username] = user

    return users


def save_users(users: dict[str, dict[str, Any]]) -> None:
    """Upsert the supplied users and delete accounts that are absent.

    This keeps the legacy whole-dictionary semantics of ``save_users``.
    Refuses to run with an empty dictionary so a failed load can never
    wipe every account. One pipelined transaction (two round trips).
    """
    if not users:
        raise ValueError("Refusing to save an empty user list.")

    with get_connection() as conn, conn.pipeline():
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO public.users
                    (username, password_hash, salt, role, location,
                     totp_secret_encrypted, totp_enrolled,
                     last_totp_step, fails, locked_until,
                     must_change_password, temp_expires, is_active)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s)
                ON CONFLICT (username) DO UPDATE SET
                    password_hash = EXCLUDED.password_hash,
                    salt = EXCLUDED.salt,
                    role = EXCLUDED.role,
                    location = EXCLUDED.location,
                    totp_secret_encrypted =
                        EXCLUDED.totp_secret_encrypted,
                    totp_enrolled = EXCLUDED.totp_enrolled,
                    last_totp_step = EXCLUDED.last_totp_step,
                    fails = EXCLUDED.fails,
                    locked_until = EXCLUDED.locked_until,
                    must_change_password =
                        EXCLUDED.must_change_password,
                    temp_expires = EXCLUDED.temp_expires,
                    is_active = EXCLUDED.is_active,
                    updated_at = NOW()
                """,
                [
                    (
                        username,
                        u["pw_hash"],
                        u.get("salt"),
                        u["role"],
                        u.get("location"),
                        u.get("totp_secret"),
                        bool(u.get("totp_enrolled", False)),
                        int(u.get("last_totp_step") or 0),
                        int(u.get("fails") or 0),
                        float(u.get("locked_until") or 0),
                        bool(u.get("must_change_password", False)),
                        u.get("temp_expires"),
                        bool(u.get("is_active", True)),
                    )
                    for username, u in users.items()
                ],
            )

            # Remove accounts that are no longer present, detaching
            # their references first, all in a single statement.
            cur.execute(
                """
                WITH gone AS (
                    SELECT id FROM public.users
                    WHERE NOT (username = ANY(%s))
                ),
                a AS (
                    UPDATE public.audit_logs SET user_id = NULL
                    WHERE user_id IN (SELECT id FROM gone)
                ),
                b AS (
                    UPDATE public.assessment_results SET assessed_by = NULL
                    WHERE assessed_by IN (SELECT id FROM gone)
                ),
                c AS (
                    UPDATE public.champion_assignments SET assigned_by = NULL
                    WHERE assigned_by IN (SELECT id FROM gone)
                ),
                d AS (
                    DELETE FROM public.champion_assignments
                    WHERE user_id IN (SELECT id FROM gone)
                )
                DELETE FROM public.users
                WHERE id IN (SELECT id FROM gone)
                """,
                (list(users),),
            )


def delete_user(username: str) -> None:
    """Delete one user account by username."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM public.users WHERE username = %s",
                (username,),
            )
            _detach_and_delete_users(cur, [row[0] for row in cur.fetchall()])


def _detach_and_delete_users(cur, user_ids: list[int]) -> None:
    """Remove references to users, then the users. Audit rows are kept."""
    if not user_ids:
        return

    cur.execute(
        "UPDATE public.audit_logs SET user_id = NULL "
        "WHERE user_id = ANY(%s)", (user_ids,),
    )
    cur.execute(
        "UPDATE public.assessment_results SET assessed_by = NULL "
        "WHERE assessed_by = ANY(%s)", (user_ids,),
    )
    cur.execute(
        "UPDATE public.champion_assignments SET assigned_by = NULL "
        "WHERE assigned_by = ANY(%s)", (user_ids,),
    )
    cur.execute(
        "DELETE FROM public.champion_assignments "
        "WHERE user_id = ANY(%s)", (user_ids,),
    )
    cur.execute(
        "DELETE FROM public.users WHERE id = ANY(%s)", (user_ids,),
    )


# ---------------------------------------------------------------------------
# Champion assignments
# ---------------------------------------------------------------------------

def get_champion_institutions(
    event: dict[str, Any], username: str
) -> list[str]:
    """Institutions assigned to a Champion for one event."""
    database_event_id = get_database_event_id(event)
    if database_event_id is None:
        return []

    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ca.institution
                FROM public.champion_assignments AS ca
                JOIN public.users AS u ON u.id = ca.user_id
                WHERE u.username = %s AND ca.event_id = %s
                ORDER BY ca.institution
                """,
                (username.strip().lower(), database_event_id),
            )
            return [row[0] for row in cur.fetchall()]


def set_champion_institutions(
    event: dict[str, Any],
    username: str,
    institutions: Iterable[str],
    assigned_by: str | None = None,
) -> None:
    """Replace a Champion's institutions for one event."""
    username = username.strip().lower()
    cleaned = sorted({
        str(item).strip() for item in institutions if str(item).strip()
    })

    database_event_id = get_database_event_id(event)
    if database_event_id is None:
        raise ValueError("Event is not registered in the database.")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM public.users WHERE username = %s",
                (username,),
            )
            user = cur.fetchone()
            if not user:
                raise ValueError(f"Unknown user: {username}")

            assigner_id = None
            if assigned_by:
                cur.execute(
                    "SELECT id FROM public.users WHERE username = %s",
                    (assigned_by.strip().lower(),),
                )
                found = cur.fetchone()
                assigner_id = found[0] if found else None

            cur.execute(
                "DELETE FROM public.champion_assignments "
                "WHERE user_id = %s AND event_id = %s",
                (user[0], database_event_id),
            )
            for institution in cleaned:
                cur.execute(
                    """
                    INSERT INTO public.champion_assignments
                        (user_id, event_id, institution, assigned_by)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (user[0], database_event_id, institution, assigner_id),
                )


def event_keys_for_champion(username: str) -> set[str]:
    """Return '<indico_event_id>_<indico_form_id>' keys for a Champion."""
    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT e.indico_event_id, e.indico_form_id
                FROM public.champion_assignments AS ca
                JOIN public.users AS u ON u.id = ca.user_id
                JOIN public.events AS e ON e.id = ca.event_id
                WHERE u.username = %s
                """,
                (username.strip().lower(),),
            )
            return {f"{eid}_{fid}" for eid, fid in cur.fetchall()}


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

def add_audit_logs(records: Iterable[dict[str, Any]]) -> None:
    """Insert audit records in one pipelined round trip.

    Each record may contain: action (required), username, role, result,
    details (dict) and created_at (datetime; defaults to now).
    """
    params = [
        (
            record.get("username"),
            record.get("username"),
            record.get("role"),
            str(record["action"]),
            record.get("result", "success"),
            Jsonb(_clean_value(record.get("details") or {})),
            record.get("created_at"),
        )
        for record in records
    ]

    if not params:
        return

    with get_autocommit_connection() as conn:
        with conn.pipeline():
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO public.audit_logs
                        (user_id, username, role, action, result,
                         details, created_at)
                    VALUES (
                        (SELECT id FROM public.users WHERE username = %s),
                        %s, %s, %s, %s, %s,
                        COALESCE(%s, NOW())
                    )
                    """,
                    params,
                )


def add_audit_log(
    action: str,
    username: str | None = None,
    role: str | None = None,
    result: str = "success",
    details: dict[str, Any] | None = None,
) -> None:
    add_audit_logs([{
        "action": action,
        "username": username,
        "role": role,
        "result": result,
        "details": details,
    }])


def count_audit_logs_from_source(source: str) -> int:
    """Count audit rows imported from a legacy file (details->'source')."""
    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM public.audit_logs "
                "WHERE details->>'imported_from' = %s",
                (source,),
            )
            return cur.fetchone()[0]


def load_audit_logs(limit: int = 500) -> list[dict[str, Any]]:
    """Most recent audit records, newest first."""
    with get_autocommit_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT created_at, username, role, action, result, details
                FROM public.audit_logs
                ORDER BY created_at DESC, id DESC
                LIMIT %s
                """,
                (int(limit),),
            )
            rows = cur.fetchall()

    return [
        {
            "timestamp": ts.isoformat(timespec="seconds"),
            "username": username,
            "role": role,
            "action": action,
            "result": result,
            "details": details,
        }
        for ts, username, role, action, result, details in rows
    ]