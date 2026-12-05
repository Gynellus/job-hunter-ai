"""Starting the dashboard on Linux."""

from __future__ import annotations

from pathlib import Path


def skip_streamlit_welcome(home: Path) -> None:
    """On its first start Streamlit asks for an email address (newsletter) and waits for Enter.
    From the menu icon that blocks the dashboard until the user answers, and without a terminal it
    never starts. Write the file Streamlit itself writes when the question is left blank."""
    creds = home / ".streamlit" / "credentials.toml"
    if creds.exists():
        return
    creds.parent.mkdir(parents=True, exist_ok=True)
    creds.write_text('[general]\nemail = ""\n', encoding="utf-8")
