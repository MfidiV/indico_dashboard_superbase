"""Manage event-specific Champion institution assignments."""

import json
import os
import tempfile

from participant_manager.paths import DATA_DIR


# v1.0.4 - Store Champion assignments separately from user accounts
ASSIGNMENTS_FILE = DATA_DIR / "champion_assignments.json"


# v1.0.4 - Load all saved Champion assignments
def load_assignments():
    try:
        return json.loads(
            ASSIGNMENTS_FILE.read_text(encoding="utf-8")
        )
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


# v1.0.4 - Save assignments using an atomic file replacement
def save_assignments(assignments):
    ASSIGNMENTS_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    fd, temp_path = tempfile.mkstemp(
        dir=ASSIGNMENTS_FILE.parent,
        suffix=".tmp"
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(
                assignments,
                file,
                indent=2,
                ensure_ascii=False
            )

        os.replace(temp_path, ASSIGNMENTS_FILE)

    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


# v1.0.4 - Generate a unique key for each event and registration form
def event_key(event):
    return f"{event['event_id']}_{event['form_id']}"


# v1.0.4 - Get institutions assigned to a Champion for an event
def get_champion_institutions(event, username):
    assignments = load_assignments()

    event_assignments = assignments.get(
        event_key(event),
        {}
    )

    return event_assignments.get(
        username.strip().lower(),
        []
    )


# v1.0.4 - Save institution assignments for one Champion
def set_champion_institutions(event, username, institutions):
    assignments = load_assignments()

    key = event_key(event)
    username = username.strip().lower()

    assignments.setdefault(key, {})

    assignments[key][username] = sorted({
        str(institution).strip()
        for institution in institutions
        if str(institution).strip()
    })

    save_assignments(assignments)


# v1.0.4 - Find events assigned to a Champion
def events_for_champion(events, username):
    assignments = load_assignments()
    username = username.strip().lower()

    return [
        event
        for event in events
        if assignments.get(
            event_key(event),
            {}
        ).get(username)
    ]