
"""Bulk approve/reject Indico registrations and record an audit trail."""

import csv
import os
import tempfile
import time
from datetime import datetime, timezone

import requests

from participant_manager import fetch_data as fd

# v2.3.0 - Audit and action configuration.
AUDIT_FILE = fd.DATA_DIR / "action_log.csv"
AUDIT_COLUMNS = [
    "time_utc", "user", "action", "event_id", "form_id",
    "registration_id", "name", "ok", "http_status", "status_after", "note",
]
MAX_CONSECUTIVE_FAILURES = 3
REJECT_VARIANTS = [
    {"submitted": "1", "rejection_reason": ""},
    {"submitted": "", "rejection_reason": ""},
    {"submitted": "1"},
]
_reject_variant = None


def _post_action(event_id, form_id, action, fields):
    url = (
        f"{fd.BASE_URL}/event/{event_id}/manage/registration/"
        f"{form_id}/registrations/{action}"
    )
    headers = {
        "Authorization": f"Bearer {os.environ['INDICO_API_TOKEN']}",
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
    return fd.extract_row(fd._get_json(url))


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


def _write_rows(path, rows):
    fd_, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")

    with os.fdopen(fd_, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fd.COLUMNS,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)

    os.replace(tmp, path)


def _append_audit(lines):
    AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    new_file = not AUDIT_FILE.exists()

    with open(AUDIT_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=AUDIT_COLUMNS)

        if new_file:
            writer.writeheader()

        writer.writerows(lines)


# v2.3.0 - Only Admins may execute Indico approval/rejection actions.
def bulk_change(event, ids, action, user, progress=None, role=None):
    if role != "admin":
        raise PermissionError(
            "Only administrators can approve or reject registrations."
        )

    if action not in ("approve", "reject"):
        raise ValueError("action must be 'approve' or 'reject'")

    event_id, form_id = event["event_id"], event["form_id"]
    path = fd.data_path(event_id, form_id)
    rows = fd.read_existing(path)

    results, audit = [], []
    in_a_row, stopped = 0, False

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
            rows[rid] = after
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

    _write_rows(path, rows.values())
    _append_audit(audit)

    return {
        "results": results,
        "total": len(ids),
        "attempted": len(results),
        "stopped": stopped,
    }
