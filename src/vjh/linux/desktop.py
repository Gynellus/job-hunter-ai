"""Linux counterpart of vjh.automation.shortcut: a freedesktop .desktop launcher.

It goes into the applications menu (~/.local/share/applications, works on GNOME, KDE, XFCE...)
and, if the desktop has a Desktop folder, there too. It runs `vjh dashboard` in a terminal:
closing the terminal stops the dashboard, like the minimised window on Windows.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from vjh.linux.paths import data_home


def file_name(title: str) -> str:
    return (re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "job-hunter") + ".desktop"


def vjh_executable() -> Path:
    exe = Path(sys.executable).parent / "vjh"
    if not exe.exists():
        raise RuntimeError(f"{exe} not found. Install the project first: pip install -e .")
    return exe


def _exec_arg(text: str) -> str:
    """One quoted Exec= argument (Desktop Entry spec). Characters that need two levels of escaping
    are refused rather than escaped wrongly."""
    if any(c in text for c in '"`$\\\n'):
        raise RuntimeError(f"unsupported character in path {text!r}: move the project to a simpler folder")
    return '"' + text.replace("%", "%%") + '"'


def _plain(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\n", " ").replace("\r", " ")


def entry(*, title: str, exe: Path, root: Path, icon: Path | None) -> str:
    lines = ["[Desktop Entry]", "Type=Application", "Version=1.0", f"Name={_plain(title)}",
             "Comment=Open the job hunter dashboard", f"Exec={_exec_arg(exe.as_posix())} dashboard",
             f"Path={_plain(root.as_posix())}", "Terminal=true", "Categories=Office;"]
    if icon:
        lines.append(f"Icon={_plain(icon.as_posix())}")
    return "\n".join(lines) + "\n"


def desktop_dir(home: Path, run=subprocess.run) -> Path | None:
    """The user's Desktop folder (localised names via xdg-user-dir), or None if there is none."""
    try:
        out = run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    folder = Path(out) if out else home / "Desktop"
    return folder if folder.is_dir() and folder != home else None


def _locations(title: str, home: Path, run) -> list[Path]:
    apps = Path(data_home(os.environ, str(home))) / "applications"
    desk = desktop_dir(home, run)
    return [apps / file_name(title)] + ([desk / file_name(title)] if desk else [])


def install(root: Path, icon_dir: Path, title: str, run=subprocess.run, home: Path | None = None,
            exe: Path | None = None) -> str:
    from vjh.automation.shortcut import make_icon
    home = home or Path.home()
    icon = make_icon(icon_dir / "vjh.png")
    text = entry(title=title, exe=exe or vjh_executable(), root=root, icon=icon)
    made: list[Path] = []
    for path in _locations(title, home, run):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
        made.append(path)
    if len(made) > 1 and shutil.which("gio"):
        try:  # GNOME shows Desktop launchers as untrusted until this is set; elsewhere harmless
            run(["gio", "set", str(made[-1]), "metadata::trusted", "true"], capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return " and ".join(str(p) for p in made)


def remove(title: str, run=subprocess.run, home: Path | None = None) -> str:
    removed = []
    for path in _locations(title, home or Path.home(), run):
        if path.exists():
            path.unlink()
            removed.append(str(path))
    return " and ".join(removed)
