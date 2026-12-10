"""Command-line entry point for event synchronisation."""
import sys

from participant_manager.fetch_data import sync_all
from utils.config import get_setting


if __name__ == "__main__":
    if not get_setting("INDICO_API_TOKEN"):
        sys.exit(
            "INDICO_API_TOKEN is not set (add it to .env, "
            ".streamlit/secrets.toml or the environment)"
        )
    sync_all(full="--full" in sys.argv)