import os
import time

import pytest

from authentication import auth, mfa
from champions import assignments as ca
from database import repository as db
from utils import audit_log

EVENT = {"event_id": 19355, "form_id": 4594, "name": "Test Event"}


def _user(role="champion", **extra):
    return {
        "role": role, "location": "Cape Town", "salt": "s", "pw_hash": "h",
        "totp_enrolled": False, "last_totp_step": 0, "fails": 0,
        "locked_until": 0.0, "must_change_password": False, **extra,
    }


# ---------------------------------------------------------------- users
def test_users_roundtrip_and_optional_keys():
    db.save_users({
        "alice": _user("admin", totp_secret="enc", temp_expires=123.5),
        "bob": _user(),
    })
    users = auth.load_users()
    assert list(users) == ["alice", "bob"]
    assert users["alice"]["totp_secret"] == "enc"
    assert users["alice"]["temp_expires"] == 123.5
    assert "totp_secret" not in users["bob"]
    assert "temp_expires" not in users["bob"]


def test_users_update_and_persist_lockout():
    db.save_users({"bob": _user()})
    users = auth.load_users()
    users["bob"].update(fails=5, locked_until=time.time() + 60)
    auth.save_users(users)
    again = auth.load_users()["bob"]
    assert again["fails"] == 5 and again["locked_until"] > time.time()


def test_save_users_deletes_missing_and_refuses_empty():
    db.save_users({"a": _user(), "b": _user()})
    db.save_users({"a": _user()})
    assert list(auth.load_users()) == ["a"]
    with pytest.raises(ValueError):
        db.save_users({})
    assert list(auth.load_users()) == ["a"]


def test_delete_user_keeps_audit_rows_and_removes_assignments():
    db.save_users({"admin": _user("admin"), "champ": _user()})
    db.save_event(EVENT)
    ca.set_champion_institutions(EVENT, "champ", ["UCT"], assigned_by="admin")
    audit_log.log_event("login", username="champ", role="champion")
    auth.delete_user("champ")
    assert "champ" not in auth.load_users()
    assert ca.get_champion_institutions(EVENT, "champ") == []
    logs = db.load_audit_logs()
    assert logs[0]["username"] == "champ"


# ---------------------------------------------------------- assignments
def test_assignments_replace_and_events_for_champion():
    db.save_users({"champ": _user()})
    db.save_event(EVENT)
    ca.set_champion_institutions(EVENT, "champ", ["UCT", "Wits", " "])
    assert ca.get_champion_institutions(EVENT, "champ") == ["UCT", "Wits"]
    ca.set_champion_institutions(EVENT, "champ", ["UCT"])
    assert ca.get_champion_institutions(EVENT, "champ") == ["UCT"]
    assert ca.events_for_champion([EVENT, {"event_id": 1, "form_id": 2}],
                                  "champ") == [EVENT]
    ca.set_champion_institutions(EVENT, "champ", [])
    assert ca.events_for_champion([EVENT], "champ") == []


def test_assignment_unknown_user_raises():
    db.save_event(EVENT)
    with pytest.raises(ValueError):
        ca.set_champion_institutions(EVENT, "ghost", ["UCT"])


# ------------------------------------------------------------ audit log
def test_audit_log_event_and_details():
    db.save_users({"admin": _user("admin")})
    assert audit_log.log_event("login", "admin", "admin", "success",
                               {"ip": "x"})
    row = db.load_audit_logs()[0]
    assert (row["action"], row["username"], row["details"]) == \
        ("login", "admin", {"ip": "x"})


def test_audit_log_never_raises_when_db_down(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(db, "add_audit_log", boom)
    assert audit_log.log_event("login", "x") is False


# ------------------------------------------------------ participants
def test_participants_assessment_roundtrip_and_status_preserved():
    row = {"ID": "1", "Name": "Ann", "Email Address": "a@x.org",
           "University/Institute": "UCT", "Status": "Pending"}
    db.save_participants(EVENT, [row])
    assert db.save_assessment_fields(EVENT, "1", "Approved", 8)
    # a later sync with no assessment values must not wipe them
    db.save_participants(EVENT, [{**row, "Status": "Complete"}])
    loaded = db.load_participants(EVENT)[0]
    assert loaded["Status"] == "Complete"
    assert loaded["Review Status"] == "Approved"
    assert loaded["Score"] in ("8", "8.0")


# --------------------------------------------------------------- sync
def test_sync_status_all_events():
    db.save_sync_status(EVENT, {"new": 3, "refreshed": 1, "failed": 0,
                                "full": True, "error": None})
    status = db.load_all_sync_status()["19355_4594"]
    assert status["new"] == 3 and status["full"] is True


# ---------------------------------------------------------------- MFA
def test_mfa_requires_configured_key(monkeypatch):
    monkeypatch.delenv("TOTP_ENC_KEY", raising=False)
    with pytest.raises(RuntimeError, match="not configured"):
        mfa.get_fernet()
    from cryptography.fernet import Fernet
    monkeypatch.setenv("TOTP_ENC_KEY", Fernet.generate_key().decode())
    assert mfa.decrypt_secret(mfa.encrypt_secret("ABC")) == "ABC"


# ------------------------------------------------- approve / reject flow
def test_bulk_change_saves_status_and_audit_and_keeps_assessment(monkeypatch):
    from participant_manager import indico_actions as ia

    row = {"ID": "7", "Name": "Zed", "Email Address": "z@x.org",
           "University/Institute": "UCT", "Status": "Pending"}
    db.save_participants(EVENT, [row])
    db.save_assessment_fields(EVENT, "7", "Approved", 9)

    class Resp:
        status_code = 200
        is_redirect = False

    monkeypatch.setattr(ia, "_post_action", lambda *a, **k: Resp())
    monkeypatch.setattr(ia, "_current_row",
                        lambda *a: {**row, "Status": "Complete"})
    monkeypatch.setattr(ia.time, "sleep", lambda s: None)

    out = ia.bulk_change(EVENT, ["7"], "approve", "admin", role="admin")
    assert out["attempted"] == 1 and not out["stopped"]

    saved = db.load_participants(EVENT)[0]
    assert saved["Status"] == "Complete"
    assert saved["Review Status"] == "Approved"

    log = db.load_audit_logs()[0]
    assert log["action"] == "registration_approve"
    assert log["result"] == "success"
    assert log["details"]["registration_id"] == "7"


def test_bulk_change_non_admin_refused():
    from participant_manager import indico_actions as ia
    with pytest.raises(PermissionError):
        ia.bulk_change(EVENT, ["1"], "approve", "bob", role="coordinator")


# ------------------------------------------------------ migration script
def test_migration_script_is_idempotent(tmp_path, monkeypatch):
    import csv
    import json
    import sys
    sys.path.insert(0, str(os.path.dirname(os.path.dirname(__file__))))
    from scripts import migrate_file_data as mig

    data = tmp_path / "data"; data.mkdir()
    logs = tmp_path / "logs"; logs.mkdir()
    (data / "users.json").write_text(json.dumps({"champ": _user()}))
    (data / "champion_assignments.json").write_text(
        json.dumps({"19355_4594": {"champ": ["UCT"]}}))
    with (data / "action_log.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "time_utc", "user", "action", "event_id", "form_id",
            "registration_id", "name", "ok", "http_status",
            "status_after", "note"])
        w.writeheader()
        w.writerow({"time_utc": "2026-01-02T03:04:05+00:00", "user": "admin",
                    "action": "approve", "event_id": 19355, "form_id": 4594,
                    "registration_id": 7, "name": "Zed", "ok": "True",
                    "http_status": 200, "status_after": "complete",
                    "note": ""})
    (logs / "audit.log").write_text(json.dumps({
        "timestamp": "2026-01-01T00:00:00+02:00", "action": "login",
        "username": "champ", "role": "champion", "result": "success",
        "details": {}}) + "\n")

    db.save_event(EVENT)
    for _ in range(2):  # second run must not duplicate anything
        mig.migrate_users(data, True)
        mig.migrate_assignments(data, True)
        mig.migrate_action_log(data, True)
        mig.migrate_audit_log(logs, True)

    assert list(auth.load_users()) == ["champ"]
    assert ca.get_champion_institutions(EVENT, "champ") == ["UCT"]
    assert len(db.load_audit_logs()) == 2
