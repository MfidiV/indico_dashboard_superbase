"""Command-line entry point for event synchronisation."""
import sys

from participant_manager.fetch_data import sync_all


if __name__ == "__main__":
    if "INDICO_API_TOKEN" not in __import__("os").environ:
        sys.exit("INDICO_API_TOKEN is not set (add it to the .env file next to the project README)")
    sync_all(full="--full" in sys.argv)
