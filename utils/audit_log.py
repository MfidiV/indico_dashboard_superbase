
"""Audit logging for the Indico Dashboard.

Version 2.2.0
"""

import json
import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path


# v2.2.0 - Audit log configuration
LOG_DIR = Path.home() / "indico_dashboard_logs"
LOG_FILE = LOG_DIR / "audit.log"

MAX_LOG_SIZE = 5 * 1024 * 1024  # 5 MB
BACKUP_COUNT = 5

_logger = None


# v2.2.0 - Configure rotating audit log
def _get_logger():
    global _logger

    if _logger is not None:
        return _logger

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(LOG_DIR, 0o700)

    logger = logging.getLogger("indico_dashboard.audit")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=MAX_LOG_SIZE,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
        )

        os.chmod(LOG_FILE, 0o600)

        handler.setFormatter(
            logging.Formatter("%(message)s")
        )

        logger.addHandler(handler)

    _logger = logger

    return _logger


# v2.2.0 - Record structured audit events
def log_event(
    action,
    username=None,
    role=None,
    result="success",
    details=None,
):
    record = {
        "timestamp": datetime.now().astimezone().isoformat(
            timespec="seconds"
        ),
        "action": str(action),
        "username": username,
        "role": role,
        "result": result,
        "details": details or {},
    }

    try:
        logger = _get_logger()

        logger.info(
            json.dumps(
                record,
                ensure_ascii=False,
                default=str,
            )
        )

        return True

    except OSError:
        return False
