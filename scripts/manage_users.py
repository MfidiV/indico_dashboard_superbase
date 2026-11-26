
"""Command-line user management."""

import argparse
import getpass
import sys
from pathlib import Path

# v1.0.4 - Add project root before importing application packages
PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

# v1.0.4 - Import authentication from the dedicated package
from authentication import auth


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    add = sub.add_parser("add")
    add.add_argument("username")
    add.add_argument("--role", choices=auth.ROLES, required=True)
    add.add_argument("--location", default=None)

    sub.add_parser("list")

    delete = sub.add_parser("delete")
    delete.add_argument("username")

    args = parser.parse_args()

    if args.cmd == "add":
        password = getpass.getpass("Password: ")

        if password != getpass.getpass("Repeat password: "):
            sys.exit("Passwords do not match")

        auth.add_user(
            args.username,
            password,
            args.role,
            args.location,
        )

        print(f"Saved {args.username} ({args.role})")

    elif args.cmd == "list":
        for name, user in auth.load_users().items():
            print(
                f"{name:30} "
                f"{user['role']:10} "
                f"{user.get('location') or ''}"
            )

    elif args.cmd == "delete":
        auth.delete_user(args.username)
        print("Deleted", args.username)


if __name__ == "__main__":
    main()
