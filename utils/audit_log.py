"""Audit logging for the Indico Dashboard.

Version 2.2.0 - records are stored in the ``audit_logs`` table.
"""

import json
import logging
from datetime import datetime

from database import repository as db

# Last-resort sink if the database is unreachable: stderr only, so no
# audit data is written to local files.
_fallback = logging.getLogger("indico_dashboard.audit")


# v2.2.0 - Record structured audit events
def log_event(
    action,
    username=None,
    role=None,
    result="success",
    details=None,
):
    try:
        db.add_audit_log(
            action=str(action),
            username=username,
            role=role,
            result=result,
            details=details,
        )
        return True

    except Exception as exc:
        _fallback.error(
            "AUDIT DB WRITE FAILED (%s): %s",
            type(exc).__name__,
            json.dumps(
                {
                    "timestamp": datetime.now().astimezone().isoformat(
                        timespec="seconds"
                    ),
                    "action": str(action),
                    "username": username,
                    "role": role,
                    "result": result,
                    "details": details or {},
                },
                ensure_ascii=False,
                default=str,
            ),
        )
        return False
