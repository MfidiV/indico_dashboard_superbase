
"""Version 2.3.0 - CSV-based bulk user administration.

Examples:
    python scripts/manage_users.py add admin@example.com --role admin
    python scripts/manage_users.py create coordinators.csv --role coordinator -o coordinator_passwords.csv
    python scripts/manage_users.py create champions.csv --role champion -o champion_passwords.csv
    python scripts/manage_users.py list
    python scripts/manage_users.py reset coordinator1
    python scripts/manage_users.py delete coordinator1

CSV input columns:
    email,username

CSV output columns:
    email,username,password
"""

import argparse
import csv
import getpass
import os
import sys
from pathlib import Path

# v2.0.0 - Add project root to Python import path
PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from authentication import auth
from utils.audit_log import log_event


# v2.2.0 - Identify CLI operations in the audit log.
def _log_cli_event(action, result, details):
    log_event(
        action,
        username="cli",
        role="system",
        result=result,
        details=details,
    )


# v2.0.0 - Add an individual user
def cmd_add(args):
    username = args.username.strip().lower()

    password = getpass.getpass("Password: ")
    confirm = getpass.getpass("Confirm password: ")

    if password != confirm:
        _log_cli_event(
            "USER_ACCOUNT_CREATE",
            "failure",
            {
                "target_username": username,
                "target_role": args.role,
                "reason": "passwords_did_not_match",
            },
        )
        sys.exit("Passwords do not match.")

    error = auth.validate_new_password(password)

    if error:
        _log_cli_event(
            "USER_ACCOUNT_CREATE",
            "failure",
            {
                "target_username": username,
                "target_role": args.role,
                "reason": "password_validation_failed",
            },
        )
        sys.exit(error)

    try:
        auth.add_user(
            username,
            password,
            args.role,
            args.location,
        )
    except ValueError as exc:
        _log_cli_event(
            "USER_ACCOUNT_CREATE",
            "failure",
            {
                "target_username": username,
                "target_role": args.role,
                "reason": "account_creation_failed",
            },
        )
        sys.exit(str(exc))
    except Exception:
        _log_cli_event(
            "USER_ACCOUNT_CREATE",
            "failure",
            {
                "target_username": username,
                "target_role": args.role,
                "reason": "account_creation_error",
            },
        )
        raise

    _log_cli_event(
        "USER_ACCOUNT_CREATE",
        "success",
        {
            "target_username": username,
            "target_role": args.role,
            "location": args.location,
            "method": "individual",
        },
    )

    print(f"Created {username} with role {args.role}.")


# v2.3.0 - Bulk-create accounts from CSV using username as the account identifier.
# Email is retained in the output CSV for future email automation.
def cmd_create(args):
    source = Path(args.emails_file)
    output = Path(args.output)

    if not source.is_file():
        sys.exit(f"Input file does not exist: {source}")

    if output.exists():
        sys.exit(
            f"{output} already exists. Secure or delete it before continuing."
        )

    # Read and validate the CSV before creating any accounts.
    records = []

    try:
        with source.open(
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as file:
            reader = csv.DictReader(file)

            required_columns = {"email", "username"}
            available_columns = set(reader.fieldnames or [])

            if not required_columns.issubset(available_columns):
                sys.exit(
                    "Invalid CSV format. Required columns: email, username"
                )

            seen_usernames = set()

            for line_number, row in enumerate(reader, start=2):
                email = (row.get("email") or "").strip().lower()
                username = (row.get("username") or "").strip().lower()

                if not email or not username:
                    sys.exit(
                        f"Invalid CSV row {line_number}: "
                        "email and username are both required."
                    )

                if username in seen_usernames:
                    continue

                seen_usernames.add(username)

                records.append({
                    "email": email,
                    "username": username,
                })

    except UnicodeDecodeError:
        sys.exit("Could not read CSV. Please save it using UTF-8 encoding.")

    except csv.Error as exc:
        sys.exit(f"CSV reading error: {exc}")

    if not records:
        sys.exit("No valid accounts found in the CSV file.")

    users = auth.load_users()

    created = []
    skipped = []

    for record in records:
        username = record["username"]

        if username in users:
            skipped.append(username)
            continue

        password = auth.generate_temp_password()

        users[username] = auth.new_user(
            password,
            args.role,
            args.location,
        )

        created.append({
            "email": record["email"],
            "username": username,
            "password": password,
        })

    if not created:
        sys.exit("No new accounts were created.")

    # Write the output CSV with restrictive permissions.
    # The output includes email for future email automation.
    descriptor = os.open(
        output,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )

    try:
        with os.fdopen(
            descriptor,
            "w",
            encoding="utf-8",
            newline="",
        ) as file:
            writer = csv.DictWriter(
                file,
                fieldnames=["email", "username", "password"],
            )

            writer.writeheader()
            writer.writerows(created)

    except Exception:
        output.unlink(missing_ok=True)

        for record in created:
            _log_cli_event(
                "USER_ACCOUNT_CREATE",
                "failure",
                {
                    "target_username": record["username"],
                    "target_role": args.role,
                    "method": "bulk",
                    "reason": "temporary_password_file_error",
                },
            )

        raise

    # Save the accounts to the configured user database.
    try:
        auth.save_users(users)

    except Exception:
        output.unlink(missing_ok=True)

        for record in created:
            _log_cli_event(
                "USER_ACCOUNT_CREATE",
                "failure",
                {
                    "target_username": record["username"],
                    "target_role": args.role,
                    "method": "bulk",
                    "reason": "account_save_failed",
                },
            )

        raise

    # v2.2.0 - Audit successful account creation.
    for record in created:
        _log_cli_event(
            "USER_ACCOUNT_CREATE",
            "success",
            {
                "target_username": record["username"],
                "target_role": args.role,
                "location": args.location,
                "method": "bulk",
            },
        )

    print(f"Created {len(created)} account(s).")
    print(f"Temporary passwords saved to: {output}")
    print(
        f"Temporary passwords expire after "
        f"{auth.TEMP_PASSWORD_DAYS} days."
    )

    if skipped:
        print("\nExisting accounts skipped:")
        for username in skipped:
            print(f"  {username}")

    print("\nSecurely distribute the passwords, then delete the output file.")


# v2.0.0 - List accounts
def cmd_list(args):
    users = auth.load_users()

    if not users:
        print("No users found.")
        return

    print(f"{'USERNAME':<35} {'ROLE':<12} {'LOCATION':<35} MFA")
    print("-" * 100)

    for username, user in sorted(users.items()):
        print(
            f"{username:<35} "
            f"{user.get('role', ''):<12} "
            f"{str(user.get('location') or ''):<35} "
            f"{'Enabled' if user.get('totp_enrolled') else 'Pending'}"
        )


# v2.0.0 - Reset password and optionally clear MFA
def cmd_reset(args):
    username = args.username.strip().lower()
    users = auth.load_users()

    if username not in users:
        _log_cli_event(
            "USER_PASSWORD_RESET",
            "failure",
            {
                "target_username": username,
                "reason": "account_not_found",
            },
        )

        if args.clear_mfa:
            _log_cli_event(
                "USER_MFA_RESET",
                "failure",
                {
                    "target_username": username,
                    "reason": "account_not_found",
                },
            )

        sys.exit(f"No such user: {username}")

    password = auth.generate_temp_password()
    user = users[username]

    try:
        auth.apply_temp_password(user, password)

        if args.clear_mfa:
            user.pop("totp_secret", None)
            user.pop("last_totp_step", None)
            user["totp_enrolled"] = False

        auth.save_users(users)

    except Exception:
        _log_cli_event(
            "USER_PASSWORD_RESET",
            "failure",
            {
                "target_username": username,
                "reason": "password_reset_error",
            },
        )

        if args.clear_mfa:
            _log_cli_event(
                "USER_MFA_RESET",
                "failure",
                {
                    "target_username": username,
                    "reason": "mfa_reset_error",
                },
            )

        raise

    _log_cli_event(
        "USER_PASSWORD_RESET",
        "success",
        {
            "target_username": username,
            "target_role": user.get("role"),
            "method": "temporary_password",
        },
    )

    if args.clear_mfa:
        _log_cli_event(
            "USER_MFA_RESET",
            "success",
            {
                "target_username": username,
                "target_role": user.get("role"),
            },
        )

    print(f"User: {username}")
    print(f"Temporary password: {password}")
    print(
        "MFA cleared. User must enrol again."
        if args.clear_mfa
        else "Existing MFA enrolment retained."
    )


# v2.0.0 - Delete account
def cmd_delete(args):
    username = args.username.strip().lower()
    users = auth.load_users()

    if username not in users:
        _log_cli_event(
            "USER_ACCOUNT_DELETE",
            "failure",
            {
                "target_username": username,
                "reason": "account_not_found",
            },
        )
        sys.exit(f"No such user: {username}")

    target_role = users[username].get("role")

    confirm = input(f"Delete {username}? Type YES to confirm: ")

    if confirm != "YES":
        _log_cli_event(
            "USER_ACCOUNT_DELETE",
            "cancelled",
            {
                "target_username": username,
                "target_role": target_role,
            },
        )
        print("Deletion cancelled.")
        return

    try:
        auth.delete_user(username)

    except Exception:
        _log_cli_event(
            "USER_ACCOUNT_DELETE",
            "failure",
            {
                "target_username": username,
                "target_role": target_role,
                "reason": "account_deletion_error",
            },
        )
        raise

    _log_cli_event(
        "USER_ACCOUNT_DELETE",
        "success",
        {
            "target_username": username,
            "target_role": target_role,
        },
    )

    print(f"Deleted {username}.")


# v2.0.0 - CLI commands
def main():
    parser = argparse.ArgumentParser(
        description="Manage Indico Dashboard users."
    )

    sub = parser.add_subparsers(
        dest="command",
        required=True,
    )

    add = sub.add_parser(
        "add",
        help="Add one user with a chosen password",
    )
    add.add_argument("username")
    add.add_argument("--role", required=True, choices=auth.ROLES)
    add.add_argument("--location")
    add.set_defaults(func=cmd_add)

    create = sub.add_parser(
        "create",
        help="Bulk-create users from a CSV file",
    )
    create.add_argument("emails_file")
    create.add_argument("--role", required=True, choices=auth.ROLES)
    create.add_argument("--location")
    create.add_argument(
        "-o",
        "--output",
        default="temp_passwords.csv",
    )
    create.set_defaults(func=cmd_create)

    listing = sub.add_parser(
        "list",
        help="List users",
    )
    listing.set_defaults(func=cmd_list)

    reset = sub.add_parser(
        "reset",
        help="Reset a user's password",
    )
    reset.add_argument("username")
    reset.add_argument("--clear-mfa", action="store_true")
    reset.set_defaults(func=cmd_reset)

    delete = sub.add_parser(
        "delete",
        help="Delete a user",
    )
    delete.add_argument("username")
    delete.set_defaults(func=cmd_delete)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
