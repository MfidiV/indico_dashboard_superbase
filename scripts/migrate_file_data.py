"""One-off import of legacy file data into PostgreSQL.

Imports, in this order:
  1. data/users.json                  -> users
  2. data/champion_assignments.json   -> champion_assignments
  3. data/action_log.csv              -> audit_logs
  4. ~/indico_dashboard_logs/audit.log (+ rotated files) -> audit_logs

Safe to re-run: existing users and assignments are never overwritten, and
audit files that were already imported are skipped.

Dry run by default. Nothing is written without --apply.

    python scripts/migrate_file_data.py            # report only
    python scripts/migrate_file_data.py --apply    # write to the database
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from database import repository as db  # noqa: E402


def _load_json(path: Path):
    if not path.exists():
        print(f"  (not found: {path})")
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def migrate_users(data_dir: Path, apply: bool) -> None:
    print("\n[1] Users")
    file_users = _load_json(data_dir / "users.json")
    if not file_users:
        return

    existing = db.load_users()
    new = {n: u for n, u in file_users.items() if n not in existing}
    print(f"  in file: {len(file_users)}  already in DB: "
          f"{len(file_users) - len(new)}  to import: {len(new)}")

    if apply and new:
        db.save_users({**existing, **new})
        print("  imported.")


def migrate_assignments(data_dir: Path, apply: bool) -> None:
    print("\n[2] Champion assignments")
    data = _load_json(data_dir / "champion_assignments.json")
    if not data:
        return

    users = db.load_users()
    imported = skipped = 0

    for key, per_user in data.items():
        try:
            event_id, form_id = (int(p) for p in key.split("_"))
        except ValueError:
            print(f"  skip bad key: {key}")
            continue
        event = {"event_id": event_id, "form_id": form_id}

        for username, institutions in per_user.items():
            if not institutions:
                continue
            if username not in users:
                print(f"  skip {username} / {key}: user not in DB")
                skipped += 1
                continue
            if db.get_database_event_id(event) is None:
                print(f"  skip {key}: event not in DB")
                skipped += 1
                continue
            if db.get_champion_institutions(event, username):
                skipped += 1
                continue

            imported += 1
            if apply:
                db.set_champion_institutions(event, username, institutions)

    print(f"  to import: {imported}  skipped: {skipped}")


def _parse_time(value: str):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def migrate_action_log(data_dir: Path, apply: bool) -> None:
    print("\n[3] Approve/reject action log")
    path = data_dir / "action_log.csv"
    if not path.exists():
        print(f"  (not found: {path})")
        return
    if db.count_audit_logs_from_source("action_log.csv"):
        print("  already imported - skipped.")
        return

    records = []
    with path.open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            ok = str(row.get("ok", "")).strip().lower() == "true"
            records.append({
                "action": f"registration_{row.get('action', '')}",
                "username": row.get("user"),
                "role": "admin",
                "result": "success" if ok else "failure",
                "created_at": _parse_time(row.get("time_utc", "")),
                "details": {
                    "imported_from": "action_log.csv",
                    "event_id": row.get("event_id"),
                    "form_id": row.get("form_id"),
                    "registration_id": row.get("registration_id"),
                    "name": row.get("name"),
                    "http_status": row.get("http_status"),
                    "status_after": row.get("status_after"),
                    "note": row.get("note"),
                },
            })

    print(f"  rows to import: {len(records)}")
    if apply and records:
        db.add_audit_logs(records)
        print("  imported.")


def migrate_audit_log(log_dir: Path, apply: bool) -> None:
    print("\n[4] Audit log")
    base = log_dir / "audit.log"
    files = [base] + [log_dir / f"audit.log.{i}" for i in range(1, 6)]
    files = [f for f in files if f.exists()]
    if not files:
        print(f"  (not found: {base})")
        return
    if db.count_audit_logs_from_source("audit.log"):
        print("  already imported - skipped.")
        return

    records, bad = [], 0
    for file in files:
        for line in file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            details = dict(item.get("details") or {})
            details["imported_from"] = "audit.log"
            records.append({
                "action": item.get("action", "unknown"),
                "username": item.get("username"),
                "role": item.get("role"),
                "result": item.get("result", "success"),
                "created_at": _parse_time(item.get("timestamp", "")),
                "details": details,
            })

    print(f"  files: {len(files)}  rows to import: {len(records)}  "
          f"unreadable lines: {bad}")
    if apply and records:
        db.add_audit_logs(records)
        print("  imported.")


def check_totp_key(data_dir: Path) -> None:
    print("\n[5] MFA encryption key")
    from authentication import mfa

    try:
        fernet = mfa.get_fernet()
    except RuntimeError as exc:
        print(f"  NOT CONFIGURED: {exc}")
        return

    failures = []
    for name, user in db.load_users().items():
        secret = user.get("totp_secret")
        if secret:
            try:
                fernet.decrypt(secret.encode())
            except Exception:
                failures.append(name)

    if failures:
        print(f"  WRONG KEY: cannot decrypt TOTP secrets for: {failures}")
        print("  Use the key from data/.totp.key.")
    else:
        print("  OK: the configured key decrypts all stored TOTP secrets "
              "(or none are stored yet).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=PROJECT_DIR / "data")
    parser.add_argument(
        "--log-dir", type=Path, default=Path.home() / "indico_dashboard_logs"
    )
    args = parser.parse_args()

    print("APPLYING CHANGES" if args.apply else "DRY RUN (use --apply)")
    migrate_users(args.data_dir, args.apply)
    migrate_assignments(args.data_dir, args.apply)
    migrate_action_log(args.data_dir, args.apply)
    migrate_audit_log(args.log_dir, args.apply)
    check_totp_key(args.data_dir)


if __name__ == "__main__":
    main()
