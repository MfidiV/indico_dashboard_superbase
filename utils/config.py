"""Read deployment settings from the environment or Streamlit secrets.

Lookup order:
  1. environment variable (also filled from a local .env file)
  2. Streamlit secrets (.streamlit/secrets.toml locally, the Secrets box
     on Streamlit Community Cloud)
  3. the supplied default

So the same code runs on a laptop, on Streamlit Cloud and on a server.
"""

import os


def get_setting(name: str, default=None):
    value = os.environ.get(name)
    if value:
        return value

    try:
        import streamlit as st

        value = st.secrets.get(name)
    except Exception:
        value = None

    if value:
        return str(value)

    return default