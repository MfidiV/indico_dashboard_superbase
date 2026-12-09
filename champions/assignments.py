"""Manage event-specific Champion institution assignments.

Stored in the ``champion_assignments`` table via the repository layer.
"""

from database import repository as db


# v1.0.4 - Generate a unique key for each event and registration form
def event_key(event):
    return f"{event['event_id']}_{event['form_id']}"


# v1.0.4 - Get institutions assigned to a Champion for an event
def get_champion_institutions(event, username):
    return db.get_champion_institutions(event, username)


# v1.0.4 - Save institution assignments for one Champion
def set_champion_institutions(
    event, username, institutions, assigned_by=None
):
    db.set_champion_institutions(
        event, username, institutions, assigned_by=assigned_by
    )


# v1.0.4 - Find events assigned to a Champion
def events_for_champion(events, username):
    keys = db.event_keys_for_champion(username)

    return [event for event in events if event_key(event) in keys]
