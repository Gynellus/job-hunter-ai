"""Linux support (vjh.linux). Pure functions run on every platform; the tests marked `real_linux`
use real Linux tools (LibreOffice, systemd-analyze, desktop-file-validate) and run in the Linux CI."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from vjh.linux import desktop, paths, processes
from vjh.linux import pdf as lpdf
from vjh.linux import schedule as lsched

LINUX = sys.platform.startswith("linux")
real_linux = pytest.mark.skipif(not LINUX, reason="needs a real Linux system")


# ---------------- paths and database ----------------

def test_windows_vars_become_xdg_data_home():
    home = "/home/anna"
    assert paths.expand_windows_vars("%LOCALAPPDATA%/job-hunter/vjh.db", {}, home) == \
        "/home/anna/.local/share/job-hunter/vjh.db"
    assert paths.expand_windows_vars("%APPDATA%/x", {"XDG_DATA_HOME": "/data"}, home) == "/data/x"
    # the XDG spec says a relative XDG_DATA_HOME must be ignored
    assert paths.expand_windows_vars("%LOCALAPPDATA%/x", {"XDG_DATA_HOME": "rel"}, home) == \
        "/home/anna/.local/share/x"
    assert paths.expand_windows_vars("%FOO%/x", {"FOO": "/foo"}, home) == "/foo/x"
    assert paths.expand_windows_vars("%NOT_SET%/100% sure", {}, home) == "%NOT_SET%/100% sure"


def test_database_path_with_percent_sign(tmp_path):
    """ConfigParser interpolation used to crash on '%' (the untranslated %LOCALAPPDATA% on Linux)."""
    from vjh.db import migrate
    db = tmp_path / "%LOCALAPPDATA%" / "100%" / "vjh.db"
    migrate.upgrade(db)
    assert db.stat().st_size > 0 and migrate.current_revision(db) == migrate.head_revision()


@pytest.mark.skipif(os.name == "nt", reason="the translation only applies outside Windows")
def test_config_puts_database_in_xdg_data_home(tmp_path, monkeypatch):
    from conftest import EXAMPLE_ROOT

    from vjh.config import load_config
    monkeypatch.delenv("VJH_DB_PATH", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    assert load_config(EXAMPLE_ROOT).db_path == tmp_path / "share" / "job-hunter" / "vjh.db"


def test_email_alerts_with_upper_case_extension(tmp_path):
    from fakeweb import FakeWeb
    from test_collectors import EML, ctx, src

    from vjh.sources.base import get_collector
    alerts = tmp_path / "imports" / "alerts"
    alerts.mkdir(parents=True)
    (alerts / "A.EML").write_bytes(EML)
    jobs = get_collector("email_alert")(src(name="Email alerts", url="file://x", kind="alerts",
                                            collector="email_alert"), ctx(FakeWeb(), tmp_path))
    assert len(jobs) == 2 and (alerts / "processed" / "A.EML").exists()


# ---------------- PDF with LibreOffice ----------------

class FakeProc:
    def __init__(self, returncode=0, err=b"", hang=False, on_run=None):
        self.returncode, self.err, self.hang, self.on_run, self.pid = returncode, err, hang, on_run, 4242

    def communicate(self, timeout=None):
        if self.hang:
            self.hang = False
            raise subprocess.TimeoutExpired("soffice", timeout)
        if self.on_run:
            self.on_run()
        return b"", self.err


def test_pdf_command_uses_private_profile_and_outdir(tmp_path):
    docx = tmp_path / "Anna_CV.docx"
    docx.write_bytes(b"x")
    calls = []

    def popen(cmd, **kw):
        calls.append((cmd, kw))
        return FakeProc(on_run=lambda: docx.with_suffix(".pdf").write_bytes(b"%PDF"))

    pdf, err = lpdf.to_pdf(docx, soffice="/usr/bin/soffice", popen=popen)
    assert pdf == docx.with_suffix(".pdf") and err is None
    cmd, kw = calls[0]
    assert cmd[:2] == ["/usr/bin/soffice", "--headless"] and cmd[-4:] == ["pdf", "--outdir", str(tmp_path), str(docx)]
    assert any(a.startswith("-env:UserInstallation=file:") for a in cmd)
    assert kw["start_new_session"] is True


def test_pdf_stale_file_is_never_reported(tmp_path):
    docx = tmp_path / "Anna_Cover_Letter.docx"
    docx.write_bytes(b"x")
    docx.with_suffix(".pdf").write_bytes(b"%PDF old")        # from the previous, longer layout
    pdf, err = lpdf.to_pdf(docx, soffice="soffice", popen=lambda cmd, **kw: FakeProc(returncode=1, err=b"boom"))
    assert pdf is None and "boom" in err and not docx.with_suffix(".pdf").exists()


def test_pdf_without_libreoffice_keeps_docx(tmp_path, monkeypatch):
    monkeypatch.setattr(lpdf, "find_soffice", lambda: None)
    pdf, err = lpdf.to_pdf(tmp_path / "a.docx")
    assert pdf is None and "fonts-crosextra-carlito" in err and ".docx is still available" in err


def test_pdf_timeout_kills_process_group(tmp_path, monkeypatch):
    killed = []
    monkeypatch.setattr(lpdf.os, "killpg", lambda pid, sig: killed.append(pid), raising=False)
    monkeypatch.setattr(lpdf.signal, "SIGKILL", 9, raising=False)
    pdf, err = lpdf.to_pdf(tmp_path / "a.docx", soffice="soffice",
                           popen=lambda cmd, **kw: FakeProc(hang=True), timeout=1)
    assert pdf is None and "longer than 1 s" in err and killed == [4242]


def test_render_uses_libreoffice_on_linux(tmp_path, monkeypatch):
    from vjh.documents import render
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(lpdf, "to_pdf", lambda p: (None, "libreoffice called"))
    assert render.to_pdf(tmp_path / "a.docx") == (None, "libreoffice called")


@real_linux
@pytest.mark.skipif(not lpdf.find_soffice(), reason="LibreOffice is not installed")
def test_real_libreoffice_conversion(tmp_path):
    from docx import Document

    from vjh.documents.render import pdf_pages
    docx = tmp_path / "Anna Muster_CV.docx"                   # a space in the name, as in real files
    d = Document()
    d.add_paragraph("Anna Muster - Laboratory technician")
    d.save(str(docx))
    pdf, err = lpdf.to_pdf(docx)
    assert err is None and pdf_pages(pdf) == 1


# ---------------- systemd timer ----------------

def test_calendar_for_every_frequency():
    assert lsched.calendar("07:30", lsched.DAYS) == "*-*-* 07:30:00"
    assert lsched.calendar("07:30", None) == "*-*-* 07:30:00"
    assert lsched.calendar("18:05", ["fri", "mon"]) == "Mon,Fri *-*-* 18:05:00"
    assert lsched.calendar("07:30", lsched.FREQUENCIES["Weekdays (Mon-Fri)"]) == "Mon,Tue,Wed,Thu,Fri *-*-* 07:30:00"
    for bad_time, days in (("7:30", None), ("24:00", None), ("07:30", [])):
        with pytest.raises(lsched.ScheduleError):
            lsched.calendar(bad_time, days)


def test_service_unit_escaping():
    text = lsched.service_unit(project_root=Path("/home/a/Jobs & Co 100%"), python=Path("/home/a/.venv/bin/python"),
                               path_env="/home/a/.local/bin:/usr/bin", env={"CLAUDE_CONFIG_DIR": "/home/a/.claude-x"})
    assert "WorkingDirectory=/home/a/Jobs & Co 100%%\n" in text
    assert 'Environment="PATH=/home/a/.local/bin:/usr/bin" "CLAUDE_CONFIG_DIR=/home/a/.claude-x"' in text
    assert 'ExecStart="/home/a/.venv/bin/python" "-m" "vjh.cli" "run-daily" "--log"' in text
    assert "Type=oneshot" in text and "TimeoutStartSec=2h" in text
    with pytest.raises(lsched.ScheduleError):
        lsched.service_unit(project_root=Path('/home/a/"quoted"'), python=Path("/p"), path_env="/usr/bin", env={})


def test_path_env_finds_claude_first():
    path = lsched.task_path_env(env={"PATH": "/usr/bin:relative:/opt/x"}, which=lambda n: "/home/a/.local/bin/claude")
    assert path.split(":")[:3] == ["/home/a/.local/bin", "/usr/bin", "/opt/x"] and "relative" not in path


def test_install_writes_units_and_calls_systemctl(tmp_path):
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    out = lsched.install("Job Hunter daily", "07:30", Path("/proj"), tmp_path / "unused", runner=runner,
                         days=["mon", "thu"], folder=tmp_path, python=Path("/proj/.venv/bin/python"),
                         path_env="/usr/bin")
    timer = (tmp_path / "job-hunter-daily.timer").read_text(encoding="utf-8")
    assert "OnCalendar=Mon,Thu *-*-* 07:30:00" in timer and "Persistent=true" in timer
    assert "WantedBy=timers.target" in timer and out.endswith("job-hunter-daily.timer")
    assert (tmp_path / "job-hunter-daily.service").exists()
    assert calls == [["systemctl", "--user", "daemon-reload"],
                     ["systemctl", "--user", "enable", "job-hunter-daily.timer"],
                     ["systemctl", "--user", "restart", "job-hunter-daily.timer"]]
    assert not (tmp_path / "unused").exists()


def test_install_reports_systemctl_errors(tmp_path):
    def missing(cmd, **kw):
        raise FileNotFoundError("systemctl")
    with pytest.raises(lsched.ScheduleError, match="systemd is not available"):
        lsched.install("x", "07:30", Path("/p"), tmp_path, runner=missing, folder=tmp_path, python=Path("/py"),
                       path_env="/usr/bin")
    failing = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Failed to connect to bus")  # noqa: E731
    with pytest.raises(lsched.ScheduleError, match="Failed to connect to bus"):
        lsched.run_now("x", runner=failing)


def test_remove(tmp_path):
    calls = []
    runner = lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", "")  # noqa: E731
    assert lsched.remove("Job Hunter daily", runner=runner, folder=tmp_path) is False and calls == []
    (tmp_path / "job-hunter-daily.timer").write_text("x")
    (tmp_path / "job-hunter-daily.service").write_text("x")
    assert lsched.remove("Job Hunter daily", runner=runner, folder=tmp_path) is True
    assert not list(tmp_path.iterdir()) and calls[0][2:4] == ["disable", "--now"]


def _show_runner(timer: str, service: str):
    def runner(cmd, **kw):
        out = timer if cmd[3].endswith(".timer") else service
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    return runner


def test_status_parsing():
    missing = _show_runner("LoadState=not-found\nActiveState=inactive\n", "ActiveState=inactive\n")
    assert lsched.status("Job Hunter daily", runner=missing) is None        # show exits 0 for unknown units

    never = _show_runner("LoadState=loaded\nActiveState=active\nNextElapseUSecRealtime=Mon 2026-12-07 07:30:00 CET\n"
                         "LastTriggerUSec=n/a\n", "ActiveState=inactive\nResult=success\nExecMainStatus=0\n")
    assert lsched.status("x", runner=never) == {"status": "active", "next_run": "Mon 2026-12-07 07:30:00 CET",
                                                "last_result": "never"}
    failed = _show_runner("LoadState=loaded\nActiveState=active\nLastTriggerUSec=Sat 2026-12-05 07:30:00 CET\n",
                          "ActiveState=failed\nResult=exit-code\nExecMainStatus=1\n")
    st = lsched.status("x", runner=failed)
    assert st["last_run"].startswith("Sat") and lsched.describe_result(st["last_result"]).startswith("1 - finished")
    running = _show_runner("LoadState=loaded\nActiveState=active\nLastTriggerUSec=Sat 2026-12-05 07:30:00 CET\n",
                           "ActiveState=activating\n")
    assert lsched.status("x", runner=running)["status"] == "running"
    manual = _show_runner("LoadState=loaded\nActiveState=active\nLastTriggerUSec=n/a\n",
                          "ActiveState=failed\nResult=exit-code\nExecMainStatus=1\n"
                          "ExecMainStartTimestamp=Sat 2026-12-05 19:59:42 UTC\n")
    st = lsched.status("x", runner=manual)                   # started with Run now, not by the timer
    assert st["last_run"] == "Sat 2026-12-05 19:59:42 UTC" and st["last_result"] == "1"
    timeout = _show_runner("LoadState=loaded\nActiveState=active\nLastTriggerUSec=Sat 2026-12-05 07:30:00 CET\n",
                           "ActiveState=failed\nResult=timeout\nExecMainStatus=15\n")
    assert lsched.status("x", runner=timeout)["last_result"] == "timeout"


def test_cli_schedule_without_scheduler_fails_cleanly(monkeypatch, capsys):
    from types import SimpleNamespace

    from vjh import cli_automation

    def no_schtasks(name):
        raise FileNotFoundError("schtasks")
    monkeypatch.setattr(cli_automation.schedule, "status", no_schtasks)
    cfg = SimpleNamespace(settings=SimpleNamespace(automation=SimpleNamespace(task_name="Job Hunter daily")))
    assert cli_automation.cmd_schedule(cfg, SimpleNamespace(schedule_cmd="status")) == 1


@real_linux
@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="systemd-analyze is not installed")
def test_real_units_pass_systemd_analyze(tmp_path):
    project = tmp_path / "Jobs & Co"                         # spaces and '&' in the project path
    project.mkdir()
    lsched.install("Job Hunter daily", "07:30", project, tmp_path, days=["mon", "wed"], folder=tmp_path,
                   python=Path(sys.executable),
                   runner=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    proc = subprocess.run(["systemd-analyze", "verify", "--man=no", str(tmp_path / "job-hunter-daily.service"),
                           str(tmp_path / "job-hunter-daily.timer")], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    cal = subprocess.run(["systemd-analyze", "calendar", lsched.calendar("07:30", ["mon", "wed"])],
                         capture_output=True, text=True)
    assert cal.returncode == 0, cal.stderr


# ---------------- desktop launcher, processes ----------------

def test_desktop_entry():
    text = desktop.entry(title="Job Hunter AI", exe=Path("/home/a/Job Hunter/.venv/bin/vjh"),
                         root=Path("/home/a/Job Hunter"), icon=Path("/home/a/Job Hunter/data/vjh.png"))
    assert 'Exec="/home/a/Job Hunter/.venv/bin/vjh" dashboard\n' in text
    assert "Path=/home/a/Job Hunter\n" in text and "Terminal=true" in text and text.startswith("[Desktop Entry]\n")
    assert desktop.file_name("Job Hunter AI") == "job-hunter-ai.desktop"
    with pytest.raises(RuntimeError):
        desktop.entry(title="x", exe=Path("/home/a/$HOME/vjh"), root=Path("/r"), icon=None)


def test_desktop_install_and_remove(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Schreibtisch").mkdir(parents=True)              # localised Desktop folder
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=str(home / "Schreibtisch") + "\n", stderr="")

    monkeypatch.setattr(desktop.shutil, "which", lambda name: "/usr/bin/gio")
    out = desktop.install(tmp_path / "proj", tmp_path / "data", "Job Hunter AI", run=run, home=home,
                          exe=Path("/proj/.venv/bin/vjh"))
    apps = home / ".local" / "share" / "applications" / "job-hunter-ai.desktop"
    desk = home / "Schreibtisch" / "job-hunter-ai.desktop"
    assert apps.exists() and desk.exists() and str(desk) in out
    assert (tmp_path / "data" / "vjh.png").exists()
    assert ["gio", "set", str(desk), "metadata::trusted", "true"] in calls
    assert desktop.remove("Job Hunter AI", run=run, home=home) and not apps.exists() and not desk.exists()


def test_desktop_without_desktop_folder(tmp_path):
    run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=str(tmp_path) + "\n", stderr="")  # noqa: E731
    assert desktop.desktop_dir(tmp_path, run) is None          # xdg-user-dir answers $HOME when unset


def test_shortcut_dispatches_to_desktop_on_linux(tmp_path, monkeypatch):
    from vjh.automation import shortcut
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(desktop, "install", lambda root, icon_dir, title: f"linux:{title}")
    assert shortcut.install(tmp_path, tmp_path, "Job Hunter AI") == "linux:Job Hunter AI"


@real_linux
@pytest.mark.skipif(not shutil.which("desktop-file-validate"), reason="desktop-file-utils is not installed")
def test_real_desktop_file_validates(tmp_path):
    f = tmp_path / "job-hunter-ai.desktop"
    f.write_text(desktop.entry(title="Job Hunter AI", exe=Path("/opt/Job Hunter/.venv/bin/vjh"),
                               root=Path("/opt/Job Hunter"), icon=None), encoding="utf-8")
    proc = subprocess.run(["desktop-file-validate", str(f)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_streamlit_welcome_question_is_skipped_once(tmp_path):
    from vjh.linux.dashboard import skip_streamlit_welcome
    skip_streamlit_welcome(tmp_path)
    creds = tmp_path / ".streamlit" / "credentials.toml"
    assert creds.read_text(encoding="utf-8") == '[general]\nemail = ""\n'
    creds.write_text('[general]\nemail = "me@example.com"\n', encoding="utf-8")
    skip_streamlit_welcome(tmp_path)                          # never overwrites the user's own answer
    assert "me@example.com" in creds.read_text(encoding="utf-8")


def test_start_detached_and_open_path(tmp_path):
    calls = []
    popen = lambda args, **kw: calls.append((args, kw))  # noqa: E731
    processes.start_detached(["vjh", "run-daily", "--log"], tmp_path, popen)
    assert calls[0][1]["start_new_session"] is True and calls[0][1]["stdin"] == subprocess.DEVNULL
    f = tmp_path / "cv.pdf"
    f.write_bytes(b"x")
    processes.open_path(f, popen)
    assert calls[1][0] == ["xdg-open", str(f)]
