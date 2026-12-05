"""Linux counterparts of the Windows-only parts (paths, PDF, schedule, desktop icon, processes).

The Windows code stays as it is: callers switch to these modules only when
sys.platform starts with "linux", through `on_linux()`.
"""

from __future__ import annotations

import sys


def on_linux() -> bool:
    return sys.platform.startswith("linux")
