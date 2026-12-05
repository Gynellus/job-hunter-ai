"""Starting programs and opening files on Linux (Windows uses CREATE_NEW_CONSOLE and os.startfile)."""

from __future__ import annotations

import subprocess
from pathlib import Path


def start_detached(args: list[str], cwd: Path, popen=subprocess.Popen) -> None:
    """Run in the background, in its own session: closing the dashboard's terminal or pressing
    Ctrl+C there must not kill a daily run halfway (on Windows it has its own console)."""
    popen(args, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
          stderr=subprocess.DEVNULL, start_new_session=True)


def open_path(path: Path, popen=subprocess.Popen) -> None:
    """Open a file or folder with the desktop's default program. OSError if xdg-open is missing."""
    start_detached(["xdg-open", str(path)], path.parent if path.is_file() else path, popen)
