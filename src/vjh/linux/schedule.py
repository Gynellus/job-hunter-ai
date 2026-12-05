"""Linux counterpart of vjh.automation.schedule: a systemd user timer instead of a Windows task.

Same public functions and the same status keys, so the CLI and the dashboard work unchanged.
Behaviour matches the Windows task: runs as the user only while the user's systemd manager runs
(i.e. while logged in), catches up missed runs (Persistent=true), never overlaps (a running
oneshot service is not started again), stops after 2 h (TimeoutStartSec).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from vjh.automation.schedule import DAY_XML, DAYS, FREQUENCIES, ScheduleError, describe_days  # noqa: F401

LABEL = "systemd timer"

SERVICE = """[Unit]
Description=Job Hunter AI: collect, filter and evaluate jobs, write the daily report. Never sends applications.

[Service]
Type=oneshot
WorkingDirectory={workdir}
Environment={environment}
ExecStart={exec_start}
TimeoutStartSec=2h
"""

TIMER = """[Unit]
Description=Job Hunter AI daily run

[Timer]
OnCalendar={calendar}
Persistent=true

[Install]
WantedBy=timers.target
"""

RESULT_CODES = {"0": "OK", "1": "finished with errors (see data/logs/daily-*.log)", "running": "running now",
                "never": "has not run yet", "timeout": "stopped (took longer than 2 hours)"}


def unit_name(task_name: str) -> str:
    """'Job Hunter daily' -> 'job-hunter-daily' (systemd unit names cannot contain spaces)."""
    return re.sub(r"[^a-z0-9]+", "-", task_name.lower()).strip("-") or "job-hunter-daily"


def unit_dir(env=os.environ, home: str | None = None) -> Path:
    xdg = env.get("XDG_CONFIG_HOME", "")
    base = Path(xdg) if xdg.startswith("/") else Path(home or os.path.expanduser("~")) / ".config"
    return base / "systemd" / "user"


def calendar(time_hhmm: str, days: list[str] | None) -> str:
    """systemd OnCalendar=: '*-*-* 07:30:00' every day, 'Mon,Thu *-*-* 07:30:00' on some days."""
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time_hhmm):
        raise ScheduleError(f"time must be HH:MM, got {time_hhmm!r}")
    chosen = [d for d in DAYS if d in set(DAYS if days is None else days)]
    if not chosen:
        raise ScheduleError("choose at least one day")
    prefix = "" if len(chosen) == 7 else ",".join(DAY_XML[d][:3] for d in chosen) + " "
    return f"{prefix}*-*-* {time_hhmm}:00"


def _value(text: str) -> str:
    """A path or PATH value inside a unit file: systemd specifiers need '%%'."""
    if any(c in text for c in '"\\\n'):
        raise ScheduleError(f"unsupported character (quote, backslash or newline) in {text!r}")
    return text.replace("%", "%%")


def _quoted(text: str) -> str:
    """One Environment= assignment: quoted (spaces allowed), '%' escaped. No '$' expansion there."""
    return '"' + _value(text) + '"'


def _arg(text: str) -> str:
    """One ExecStart= argument: quoted, with '%' and '$' escaped ($ is expanded in ExecStart=)."""
    return '"' + _value(text).replace("$", "$$") + '"'


# Variables the run depends on that the systemd user manager would not pass on.
PASSED_ENV = ("CLAUDE_CONFIG_DIR", "VJH_DB_PATH")


def service_unit(*, project_root: Path, python: Path, path_env: str, env=os.environ) -> str:
    assignments = [f"PATH={path_env}"] + [f"{k}={env[k]}" for k in PASSED_ENV if env.get(k)]
    return SERVICE.format(workdir=_value(project_root.as_posix()),
                          environment=" ".join(_quoted(a) for a in assignments),
                          exec_start=" ".join(_arg(a) for a in (python.as_posix(), "-m", "vjh.cli", "run-daily", "--log")))


def task_path_env(env=os.environ, which=shutil.which) -> str:
    """PATH for the timer. The systemd user manager often lacks ~/.local/bin, where Claude Code's
    installer puts `claude`: without it the 7:30 run could not find Claude."""
    dirs: list[str] = []
    claude = which("claude")
    if claude and claude.startswith("/"):
        dirs.append(claude.rsplit("/", 1)[0])
    dirs += [p for p in env.get("PATH", "").split(":") if p.startswith("/")]
    dirs += ["/usr/local/bin", "/usr/bin", "/bin"]
    return ":".join(dict.fromkeys(dirs))


def _systemctl(args: list[str], runner=subprocess.run) -> subprocess.CompletedProcess:
    try:
        return runner(["systemctl", "--user", *args], capture_output=True, text=True, encoding="utf-8",
                      errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScheduleError(f"systemd is not available here ({exc}). Run `vjh run-daily` yourself "
                            "or add it to your own scheduler.") from exc


def _check(proc: subprocess.CompletedProcess, what: str) -> None:
    if proc.returncode != 0:
        raise ScheduleError((proc.stderr or proc.stdout or "").strip() or f"systemctl {what} failed")


def install(name: str, time_hhmm: str, project_root: Path, xml_dir: Path, runner=subprocess.run,
            days: list[str] | None = None, folder: Path | None = None, python: Path | None = None,
            path_env: str | None = None) -> str:
    """xml_dir is unused (kept so callers stay the same as on Windows)."""
    unit = unit_name(name)
    folder = folder or unit_dir()
    timer = TIMER.format(calendar=calendar(time_hhmm, days))
    service = service_unit(project_root=project_root, python=python or Path(sys.executable),
                           path_env=path_env or task_path_env())
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{unit}.service").write_text(service, encoding="utf-8")
    (folder / f"{unit}.timer").write_text(timer, encoding="utf-8")
    _check(_systemctl(["daemon-reload"], runner), "daemon-reload")
    _check(_systemctl(["enable", f"{unit}.timer"], runner), "enable")
    # restart, not start: an already running timer must pick up a new time
    _check(_systemctl(["restart", f"{unit}.timer"], runner), "restart")
    return (folder / f"{unit}.timer").as_posix()


def remove(name: str, runner=subprocess.run, folder: Path | None = None) -> bool:
    unit = unit_name(name)
    folder = folder or unit_dir()
    files = [folder / f"{unit}.timer", folder / f"{unit}.service"]
    if not any(f.exists() for f in files):
        return False
    _systemctl(["disable", "--now", f"{unit}.timer"], runner)     # may fail if already stopped: fine
    for f in files:
        f.unlink(missing_ok=True)
    _systemctl(["daemon-reload"], runner)
    return True


def run_now(name: str, runner=subprocess.run) -> None:
    _check(_systemctl(["start", "--no-block", f"{unit_name(name)}.service"], runner), "start")


def describe_result(code: str) -> str:
    return f"{code} - {RESULT_CODES[code]}" if code in RESULT_CODES else code


def _show(unit: str, props: list[str], runner) -> dict[str, str]:
    proc = _systemctl(["show", unit, *(f"--property={p}" for p in props)], runner)
    if proc.returncode != 0:
        return {}
    return dict(line.partition("=")[::2] for line in (proc.stdout or "").splitlines() if "=" in line)


def status(name: str, runner=subprocess.run) -> dict[str, str] | None:
    """None if the timer does not exist (or systemd is not reachable). Keys as on Windows."""
    unit = unit_name(name)
    try:
        timer = _show(f"{unit}.timer", ["LoadState", "ActiveState", "NextElapseUSecRealtime", "LastTriggerUSec"],
                      runner)
        service = _show(f"{unit}.service", ["ActiveState", "Result", "ExecMainStatus", "ExecMainStartTimestamp"],
                        runner)
    except ScheduleError:
        return None
    # `systemctl show` succeeds even for a unit that does not exist: LoadState tells
    if timer.get("LoadState") != "loaded":
        return None
    out = {"status": "running" if service.get("ActiveState") == "activating" else timer.get("ActiveState", "?")}
    if timer.get("NextElapseUSecRealtime"):
        out["next_run"] = timer["NextElapseUSecRealtime"]
    # the service knows its last start, also a manual one (Run now); the timer only its own triggers
    for last in (service.get("ExecMainStartTimestamp", ""), timer.get("LastTriggerUSec", "")):
        if last and last != "n/a":
            out["last_run"] = last
            break
    if out["status"] == "running":
        out["last_result"] = "running"
    elif not out.get("last_run"):
        out["last_result"] = "never"
    elif service.get("Result") == "timeout":
        out["last_result"] = "timeout"
    else:
        out["last_result"] = service.get("ExecMainStatus", "?")
    return out
