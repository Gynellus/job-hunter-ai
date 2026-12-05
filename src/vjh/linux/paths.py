"""Windows-style %VARS% in configured paths, translated for Linux/macOS.

config/settings.yaml is shared by every platform and keeps "%LOCALAPPDATA%/job-hunter/vjh.db".
Python's posixpath.expandvars leaves %VAR% alone, so without this the database would land in a
folder literally named "%LOCALAPPDATA%" inside the project.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

_WIN_VAR = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)%")
# Per-user application data on Windows -> XDG data home on Linux.
_APP_DATA_VARS = {"LOCALAPPDATA", "APPDATA"}


def data_home(env: Mapping[str, str], home: str) -> str:
    """$XDG_DATA_HOME, or ~/.local/share (XDG Base Directory spec: a relative value is ignored)."""
    xdg = env.get("XDG_DATA_HOME", "")
    return xdg if xdg.startswith("/") else f"{home.rstrip('/')}/.local/share"


def expand_windows_vars(path: str, env: Mapping[str, str], home: str) -> str:
    """%LOCALAPPDATA% / %APPDATA% -> XDG data home; any other %NAME% -> $NAME if set, else unchanged."""
    def sub(m: re.Match[str]) -> str:
        name = m.group(1)
        if name.upper() in _APP_DATA_VARS:
            return data_home(env, home)
        return env.get(name, m.group(0))
    return _WIN_VAR.sub(sub, path)
