
"""Bulk approve/reject Indico registrations and record an audit trail."""
import os
import time
from datetime import datetime, timezone

import requests

from database import repository as db
from participant_manager import fetch_data as fd
from utils.config import get_setting

# v2.3.0 - Action configuration. Audit rows go to the audit_logs table.
MAX_CONSECUTIVE_FAILURES = 3
REJECT_VARIANTS = [
    {"submitted": "1", "rejection_reason": ""},
    {"submitted": "", "rejection_reason": ""},
    {"submitted": "1"},
]
_reject_variant = None

def _token():
    token = get_setting("INDICO_API_TOKEN")

    if not token:
        raise RuntimeError("INDICO_API_TOKEN is not configured.")

    return token

def _post_action(event_id, form_id, action, fields):
    url = (
        f"{fd.BASE_URL}/event/{event_id}/manage/registration/"
        f"{form_id}/registrations/{action}"
    )
    headers = {
        "Authorization": f"Bearer {get_setting('INDICO_API_TOKEN')}",
        "Accept": "application/json",
    }
    return requests.post(
        url,
        headers=headers,
        data=fields,
        timeout=30,
        allow_redirects=False,
    )


def _current_row(event_id, form_id, registration_id):
    url = (
        f"{fd.BASE_URL}/api/checkin/event/{event_id}/forms/"
        f"{form_id}/registrations/{registration_id}"
    )
    token = get_setting("INDICO_API_TOKEN")

    with requests.Session() as session:
        return fd.extract_row(fd._get_json(session, url, token))


def _is_done(action, status):
    return status == "rejected" if action == "reject" else status != "pending"


def _run(event_id, form_id, action, rid):
    global _reject_variant

    if action == "approve":
        variants = [{}]
    elif _reject_variant is not None:
        variants = [REJECT_VARIANTS[_reject_variant]]
    else:
        variants = REJECT_VARIANTS

    response = after = None

    for extra in variants:
        response = _post_action(
            event_id,
            form_id,
            action,
            {"registration_id": rid, **extra},
        )
        after = _current_row(event_id, form_id, rid)

        if _is_done(action, after["Status"]):
            if action == "reject":
                _reject_variant = REJECT_VARIANTS.index(extra)

            return response, after, True

    return response, after, False


def _record_audit(user, role, action, lines):
    """Persist per-registration action results to audit_logs."""
    db.add_audit_logs([
        {
            "action": f"registration_{action}",
            "username": user,
            "role": role,
            "result": "success" if line["ok"] else "failure",
            "created_at": datetime.fromisoformat(line["time_utc"]),
            "details": {
                key: line[key]
                for key in (
                    "event_id", "form_id", "registration_id", "name",
                    "http_status", "status_after", "note",
                )
            },
        }
        for line in lines
    ])


# v2.3.0 - Only Admins may execute Indico approval/rejection actions.
def bulk_change(event, ids, action, user, progress=None, role=None):
    if role != "admin":
        raise PermissionError(
            "Only administrators can approve or reject registrations."
        )

    if action not in ("approve", "reject"):
        raise ValueError("action must be 'approve' or 'reject'")

    event_id, form_id = event["event_id"], event["form_id"]
    rows = fd.read_existing(event)
    changed = {}

    results, audit = [], []
    in_a_row, stopped = 0, False

    try:
        for i, rid in enumerate(ids, 1):
            rid = str(rid)

            res = {
                "ID": rid,
                "Name": rows.get(rid, {}).get("Name", ""),
                "ok": False,
                "http": None,
                "status_after": "",
                "note": "",
            }

            try:
                response, after, ok = _run(
                    event_id,
                    form_id,
                    action,
                    rid,
                )

                res["http"] = response.status_code
                changed[rid] = fd.preserve_local_fields(after, rows.get(rid))
                res["status_after"] = after["Status"]
                res["ok"] = ok

                if not ok:
                    res["note"] = (
                        f"HTTP {response.status_code}, status unchanged"
                    )

                    if response.is_redirect:
                        res["note"] += (
                            f" (redirect to "
                            f"{response.headers.get('Location')})"
                        )

            except requests.exceptions.RequestException as e:
                res["note"] = f"{type(e).__name__}: {e}"

            results.append(res)

            audit.append({
                "time_utc": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"
                ),
                "user": user,
                "action": action,
                "event_id": event_id,
                "form_id": form_id,
                "registration_id": rid,
                "name": res["Name"],
                "ok": res["ok"],
                "http_status": res["http"],
                "status_after": res["status_after"],
                "note": res["note"],
            })

            in_a_row = 0 if res["ok"] else in_a_row + 1

            if progress:
                progress(i, len(ids))

            if in_a_row >= MAX_CONSECUTIVE_FAILURES:
                stopped = True
                break

            time.sleep(0.2)

    finally:
        # Actions already sent to Indico must always be recorded.
        if changed:
            db.save_participants(event, list(changed.values()))

        if audit:
            _record_audit(user, role, action, audit)

    return {
        "results": results,
        "total": len(ids),
        "attempted": len(results),
        "stopped": stopped,
    }
