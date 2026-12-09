"""Fetch Indico registrations and maintain local event CSV files."""

import csv
import json
import os
import tempfile
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

from participant_manager.paths import DATA_DIR, PROJECT_DIR

load_dotenv(PROJECT_DIR / ".env")

BASE_URL = os.environ.get("INDICO_BASE_URL", "https://indico.global")
EVENTS_FILE = DATA_DIR / "events.json"
STATUS_FILE = DATA_DIR / "sync_status.json"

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


def preserve_local_fields(new_row, old_row):
    if old_row:
        new_row["Review Status"] = old_row.get("Review Status", "")
        new_row["Score"] = old_row.get("Score", "")
    return new_row


def _write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def _read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def load_events():
    return _read_json(EVENTS_FILE, [])


def save_events(events):
    _write_atomic(
        EVENTS_FILE,
        json.dumps(events, indent=2, ensure_ascii=False)
    )


def load_status():
    return _read_json(STATUS_FILE, {})


def data_path(event_id, form_id):
    return DATA_DIR / f"event_{event_id}_form_{form_id}.csv"


def _get_json(url, session=None):
    """Fetch JSON using the supplied session when available."""
    token = os.environ["INDICO_API_TOKEN"]

    client = session if session is not None else requests

    response = client.get(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
        timeout=(10, 60),
    )

    response.raise_for_status()
    return response.json()


def field_value(field):
    data = field.get("data")

    if isinstance(data, dict):
        choices = {
            c["id"]: c["caption"].strip()
            for c in field.get("choices", [])
        }

        return "; ".join(
            choices.get(cid, cid)
            for cid in data
        )

    return "" if data is None else str(data)


def extract_row(reg):
    fields = {}

    for section in reg["registration_data"]:
        for field in section["fields"]:
            fields.setdefault(field["title"].strip(), field)

    reg_date = reg.get("registration_date")

    if reg_date:
        reg_date = datetime.fromisoformat(
            reg_date
        ).strftime("%Y-%m-%d %H:%M")

    row = {
        "ID": reg["id"],
        "Name": reg["full_name"],
        "Status": reg.get("state", ""),
        "Registration Date": reg_date or "",
    }

    for column, title in FIELD_TITLES.items():
        row[column] = (
            field_value(fields[title])
            if title in fields
            else ""
        )

    if (
        row["University/Institute"].lower() == "other"
        and "If other Specify" in fields
    ):
        specified = field_value(fields["If other Specify"])

        if specified:
            row["University/Institute"] = f"Other ({specified})"

    return row


def read_existing(path):
    if not path.exists():
        return {}

    with open(path, newline="", encoding="utf-8-sig") as f:
        return {
            row["ID"]: row
            for row in csv.DictReader(f)
        }


def fetch_rows(
    event_id,
    form_id,
    existing,
    full=False,
    pause=0.1,
    progress_callback=None,
):
    """
    Fetch registrations from Indico.

    progress_callback, when supplied, receives:
        progress_callback(processed_count, total_count)
    """

    base = (
        f"{BASE_URL}/api/checkin/event/"
        f"{event_id}/forms/{form_id}/registrations"
    )

    rows = []
    new = 0
    refreshed = 0
    failed = 0

    # Reuse one HTTP session for the listing and all registration
    # detail requests. This allows HTTP connections to be reused.
    with requests.Session() as session:

        listing = _get_json(
            f"{base}/",
            session=session
        )

        if isinstance(listing, dict):
            listing = listing.get(
                "registrations",
                listing.get("results", [])
            )

        total = len(listing)
        processed = 0

        if progress_callback:
            progress_callback(0, total)

        for item in listing:

            detail_request_attempted = False

            try:
                rid = str(item["id"])
                old = existing.get(rid)

                # Some listing responses already contain all
                # registration data. Use it without another request.
                if "registration_data" in item:

                    new_row = extract_row(item)

                    rows.append(
                        preserve_local_fields(new_row, old)
                    )

                    if old is None:
                        new += 1

                    continue

                needs = (
                    full
                    or old is None
                    or old.get("Status") in REFRESH_STATES
                )

                # Keep existing data when this registration does
                # not need to be fetched again.
                if not needs:
                    rows.append(old)
                    continue

                detail_request_attempted = True

                try:
                    registration = _get_json(
                        f"{base}/{rid}",
                        session=session
                    )

                    new_row = extract_row(registration)

                    rows.append(
                        preserve_local_fields(new_row, old)
                    )

                    if old is None:
                        new += 1
                    else:
                        refreshed += 1

                except requests.exceptions.RequestException:
                    failed += 1

                    # Keep the previous row if the detail request
                    # fails. Do not discard existing local data.
                    if old:
                        rows.append(old)

            finally:
                # Preserve the existing pause after individual
                # registration requests. No pause is added for
                # registrations that do not need a detail request.
                if detail_request_attempted and pause:
                    time.sleep(pause)

                processed += 1

                if progress_callback:
                    progress_callback(processed, total)

    return rows, {
        "new": new,
        "refreshed": refreshed,
        "failed": failed,
    }


def save_assessment_fields(event_id, form_id, updates):
    path = data_path(event_id, form_id)
    rows = read_existing(path)

    for update in updates.to_dict("records"):
        rid = str(update["ID"])

        if rid not in rows:
            continue

        rows[rid]["Score"] = update["Score"]
        rows[rid]["Review Status"] = update["Review Status"]

    path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp = tempfile.mkstemp(
        dir=path.parent,
        suffix=".tmp"
    )

    with os.fdopen(
        fd,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=COLUMNS,
            extrasaction="ignore"
        )

        writer.writeheader()
        writer.writerows(rows.values())

    os.replace(tmp, path)


def sync_event(event, full=False, progress_callback=None):
    key = f"{event['event_id']}_{event['form_id']}"

    status = load_status()

    try:
        path = data_path(
            event["event_id"],
            event["form_id"]
        )

        rows, stats = fetch_rows(
            event["event_id"],
            event["form_id"],
            read_existing(path),
            full=full,
            progress_callback=progress_callback,
        )

        # Write the refreshed CSV only after fetching has completed.
        # If fetching fails before this point, the previous CSV
        # remains untouched.
        path.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp = tempfile.mkstemp(
            dir=path.parent,
            suffix=".tmp"
        )

        with os.fdopen(
            fd,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as f:

            writer = csv.DictWriter(
                f,
                fieldnames=COLUMNS
            )

            writer.writeheader()
            writer.writerows(rows)

        os.replace(tmp, path)

        status[key] = {
            "time": datetime.now(
                timezone.utc
            ).isoformat(timespec="seconds"),
            "count": len(rows),
            "new": stats["new"],
            "refreshed": stats["refreshed"],
            "failed": stats["failed"],
            "full": full,
            "error": None,
        }

    except Exception as e:

        prev = status.get(key, {})

        status[key] = {
            **prev,
            "error": f"{type(e).__name__}: {e}"
        }

    _write_atomic(
        STATUS_FILE,
        json.dumps(status, indent=2)
    )

    return status[key]


def sync_all(full=False):
    for event in load_events():

        result = sync_event(
            event,
            full=full
        )

        print(
            datetime.now().isoformat(timespec="seconds"),
            event.get("name"),
            result
        )