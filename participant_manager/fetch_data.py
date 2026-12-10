
"""Fetch Indico registrations and persist them in PostgreSQL."""

import os
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

from participant_manager.paths import PROJECT_DIR
from database import repository as db
from utils.config import get_setting


load_dotenv(PROJECT_DIR / ".env")

BASE_URL = get_setting(
    "INDICO_BASE_URL",
    "https://indico.global",
).rstrip("/")

FIELD_TITLES = {
    "Title": "Title",
    "Email Address": "Email Address",
    "University/Institute": "University/Institute",
    "Preferred designated location": "Preferred designated location",
    "Degree": "Degree",
    "Years of Study": "Year of Study",
    "Phone Number": "Phone Number",
    "Food Requirements": "Food  Requirements",
}

COLUMNS = (
    ["ID", "Name", "Status", "Registration Date"]
    + list(FIELD_TITLES)
    + ["Review Status", "Score"]
)

REFRESH_STATES = ()


# ---------------------------------------------------------------------
# Events and sync status
# ---------------------------------------------------------------------

def load_events():
    """Load configured events from PostgreSQL."""
    return db.load_events()


def save_events(events):
    """Save the supplied event list to PostgreSQL.

    Events omitted from the supplied list are deactivated rather than
    deleted, preserving their participant and assessment records.
    """

    current_events = db.load_events()

    supplied_keys = {
        (
            int(event["event_id"]),
            int(event["form_id"]),
        )
        for event in events
    }

    for event in events:
        db.save_event(event)

    for event in current_events:
        key = (
            int(event["event_id"]),
            int(event["form_id"]),
        )

        if key not in supplied_keys:
            db.deactivate_event(event)


def load_status(event=None):
    """Load sync status for an event.

    Without an event, returns every event keyed by "<event_id>_<form_id>".
    """

    if event is None:
        return db.load_all_sync_status()

    return db.load_sync_status(event) or {}


def load_participant_rows(event):
    """Return an event's participant rows (list of dicts) from PostgreSQL."""
    return db.load_participants(event)


# ---------------------------------------------------------------------
# Indico API
# ---------------------------------------------------------------------

def _get_json(session, url, token):
    """Perform an authenticated Indico API GET request."""

    response = session.get(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
        timeout=(10, 60),
    )

    response.raise_for_status()
    return response.json()


def _registration_id(registration):
    """Extract the registration identifier from an API response."""

    registration_id = (
        registration.get("id")
        or registration.get("registration_id")
        or registration.get("registrationId")
    )

    if registration_id is None:
        raise ValueError("Indico registration has no ID.")

    return str(registration_id)


# ---------------------------------------------------------------------
# Registration field extraction
# ---------------------------------------------------------------------

def field_value(data, choices=None):
    """Convert Indico field data into a readable string."""

    if data is None:
        return ""

    if isinstance(data, dict):
        if choices is None:
            choices = {}

        values = []

        for choice_id, selected in data.items():
            if not selected:
                continue

            caption = choices.get(str(choice_id), choice_id)

            if isinstance(caption, dict):
                caption = caption.get("caption", choice_id)

            values.append(str(caption).strip())

        return "; ".join(value for value in values if value)

    if isinstance(data, list):
        return "; ".join(
            str(value).strip()
            for value in data
            if value is not None and str(value).strip()
        )

    return str(data)


def _registration_fields(registration):
    """Flatten registration form fields into a title/value mapping."""

    registration_data = registration.get("registration_data", [])

    if isinstance(registration_data, dict):
        registration_data = registration_data.get("fields", [])

    fields = {}

    for section in registration_data or []:
        section_fields = (
            section.get("fields", [])
            if isinstance(section, dict)
            else []
        )

        for field in section_fields:
            if not isinstance(field, dict):
                continue

            title = str(field.get("title", "")).strip()

            if not title or title in fields:
                continue

            choices = {}

            for choice in field.get("choices", []) or []:
                if not isinstance(choice, dict):
                    continue

                choice_id = choice.get("id")
                caption = choice.get("caption")

                if choice_id is not None and caption is not None:
                    choices[str(choice_id)] = caption

            fields[title] = field_value(
                field.get("data"),
                choices,
            )

    return fields


def extract_row(registration):
    """Convert an Indico registration into the dashboard row format."""

    registration_id = _registration_id(registration)

    fields = _registration_fields(registration)

    name = (
        registration.get("friendly_id")
        or registration.get("name")
        or registration.get("full_name")
        or ""
    )

    registration_status = (
        registration.get("state")
        or registration.get("status")
        or ""
    )

    registration_date = (
        registration.get("registration_date")
        or registration.get("registrationDate")
        or ""
    )

    if registration_date:
        try:
            parsed_date = datetime.fromisoformat(
                str(registration_date).replace("Z", "+00:00")
            )
            registration_date = parsed_date.strftime(
                "%Y-%m-%d %H:%M"
            )
        except (TypeError, ValueError):
            registration_date = str(registration_date)

    row = {
        "ID": registration_id,
        "Name": name,
        "Status": registration_status,
        "Registration Date": registration_date,
    }

    for column, field_title in FIELD_TITLES.items():
        row[column] = fields.get(field_title, "")

    # Indico may use an "Other" option with a separate text field.
    university = row.get("University/Institute", "")

    if university and university.strip().lower() == "other":
        other_value = (
            fields.get("Other (specify)")
            or fields.get("Other")
            or ""
        )

        if other_value:
            row["University/Institute"] = other_value

    row["Review Status"] = None
    row["Score"] = None

    return row


def preserve_local_fields(new_row, old_row):
    """Preserve assessment fields when refreshing Indico data."""

    if not old_row:
        return new_row

    new_row["Review Status"] = old_row.get("Review Status")
    new_row["Score"] = old_row.get("Score")

    return new_row


# ---------------------------------------------------------------------
# Existing participant records
# ---------------------------------------------------------------------

def read_existing(event):
    """Load existing participant records from PostgreSQL."""

    rows = db.load_participants(event)

    return {
        str(row["ID"]): row
        for row in rows
        if row.get("ID") is not None
    }


def save_assessment_fields(event, rows):
    """Persist assessment fields without replacing Indico registration data."""

    existing = read_existing(event)

    for row in rows:
        registration_id = str(row.get("ID", ""))

        if registration_id not in existing:
            continue

        existing[registration_id]["Review Status"] = row.get(
            "Review Status"
        )
        existing[registration_id]["Score"] = row.get("Score")

    db.save_participants(event, list(existing.values()))


# ---------------------------------------------------------------------
# Registration synchronisation
# ---------------------------------------------------------------------

def fetch_rows(
    event_id,
    form_id,
    existing,
    full=False,
    pause=0.1,
    progress_callback=None,
):
    """Fetch registrations from Indico.

    Existing registrations are reused unless a full refresh is requested,
    the registration is new, or its status is configured for refreshing.

    Failed detail requests preserve the existing participant record.
    """

    token = get_setting("INDICO_API_TOKEN")
    
    if not token:
        raise RuntimeError("INDICO_API_TOKEN is not configured.")

    base_url = (
        f"{BASE_URL}/api/checkin/event/{event_id}"
        f"/forms/{form_id}/registrations"
    )

    session = requests.Session()

    response_data = _get_json(
        session,
        f"{base_url}/",
        token,
    )

    if isinstance(response_data, dict):
        registrations = (
            response_data.get("registrations")
            or response_data.get("results")
            or []
        )
    else:
        registrations = response_data

    rows = []
    new_count = 0
    refreshed_count = 0
    failed_count = 0

    total = len(registrations)

    try:
        for index, registration in enumerate(registrations, start=1):
            registration_id = _registration_id(registration)
            old_row = existing.get(registration_id)

            needs_detail = (
                full
                or old_row is None
                or old_row.get("Status") in REFRESH_STATES
            )

            try:
                if "registration_data" in registration and not needs_detail:
                    row = extract_row(registration)

                elif "registration_data" in registration and old_row is None:
                    row = extract_row(registration)

                elif needs_detail:
                    detail_url = f"{base_url}/{registration_id}"

                    detail = _get_json(
                        session,
                        detail_url,
                        token,
                    )

                    row = extract_row(detail)

                    if old_row is None:
                        new_count += 1
                    else:
                        refreshed_count += 1

                    if pause:
                        time.sleep(pause)

                else:
                    row = dict(old_row)

                row = preserve_local_fields(row, old_row)
                rows.append(row)

            except requests.RequestException:
                failed_count += 1

                if old_row:
                    rows.append(old_row)

            except (ValueError, KeyError, TypeError):
                failed_count += 1

                if old_row:
                    rows.append(old_row)

            if progress_callback:
                progress_callback(index, total)

    finally:
        session.close()

    return rows, new_count, refreshed_count, failed_count


# ---------------------------------------------------------------------
# Event synchronisation
# ---------------------------------------------------------------------

def sync_event(
    event,
    full=False,
    pause=0.1,
    progress_callback=None,
):
    """Synchronise one event from Indico into PostgreSQL."""

    started_at = datetime.now(timezone.utc)

    status = {
        "time": started_at.isoformat(),
        "new": 0,
        "refreshed": 0,
        "failed": 0,
        "full": bool(full),
        "error": None,
    }

    try:
        db.save_event(event)

        existing = read_existing(event)

        rows, new_count, refreshed_count, failed_count = fetch_rows(
            event["event_id"],
            event["form_id"],
            existing,
            full=full,
            pause=pause,
            progress_callback=progress_callback,
        )

        db.save_participants(event, rows)

        status.update({
            "new": new_count,
            "refreshed": refreshed_count,
            "failed": failed_count,
        })

    except Exception as exc:
        status["error"] = f"{type(exc).__name__}: {exc}"

    try:
        db.save_sync_status(event, status)
    except Exception as exc:
        if status["error"]:
            status["error"] += (
                f" | Could not save sync status: {exc}"
            )
        else:
            status["error"] = (
                f"Could not save sync status: {exc}"
            )

    return status


def sync_all(full=False, pause=0.1):
    """Synchronise all configured events."""

    events = load_events()
    results = {}

    for event in events:
        key = f"{event['event_id']}_{event['form_id']}"

        results[key] = sync_event(
            event,
            full=full,
            pause=pause,
        )

    return results
