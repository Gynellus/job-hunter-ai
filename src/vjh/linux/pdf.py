"""docx -> PDF with LibreOffice (Linux has no Microsoft Word, so docx2pdf cannot work there).

The CV and letter use Calibri. Install the metric-compatible Carlito font
(Debian/Ubuntu: fonts-crosextra-carlito, Fedora: google-carlito-fonts, Arch: ttf-carlito),
otherwise lines wrap differently and the page counts no longer match Word.
"""

from __future__ import annotations

import atexit
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

INSTALL_HINT = ("Install LibreOffice Writer and the Carlito font (Debian/Ubuntu: sudo apt install "
                "libreoffice-writer fonts-crosextra-carlito; Fedora: sudo dnf install libreoffice-writer "
                "google-carlito-fonts; Arch: sudo pacman -S libreoffice-fresh ttf-carlito)")
TIMEOUT_SECONDS = 120
_profile_dir: Path | None = None


def find_soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _profile_uri() -> str:
    """One private LibreOffice profile per process. With the user's own profile, conversion silently
    does nothing while LibreOffice is open; two conversions sharing a profile fail silently too."""
    global _profile_dir
    if _profile_dir is None:
        _profile_dir = Path(tempfile.mkdtemp(prefix="vjh-libreoffice-"))
        atexit.register(shutil.rmtree, _profile_dir, ignore_errors=True)
    return _profile_dir.as_uri()


def command(soffice: str, docx: Path, profile_uri: str) -> list[str]:
    return [soffice, "--headless", "--norestore", "--nologo", "--nolockcheck",
            f"-env:UserInstallation={profile_uri}",
            "--convert-to", "pdf", "--outdir", str(docx.parent), str(docx)]


def _kill_group(proc: subprocess.Popen) -> None:
    # soffice starts oosplash, which starts soffice.bin: killing only the first leaves an orphan
    # holding the profile lock, so the whole process group goes.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def to_pdf(docx_path: Path, *, soffice: str | None = None, popen=subprocess.Popen,
           timeout: float = TIMEOUT_SECONDS) -> tuple[Path | None, str | None]:
    """Same contract as vjh.documents.render.to_pdf: (pdf_path, None) or (None, error)."""
    exe = soffice or find_soffice()
    if not exe:
        return None, f"PDF conversion needs LibreOffice, which was not found. {INSTALL_HINT}. The .docx is still available."
    pdf = docx_path.with_suffix(".pdf")
    pdf.unlink(missing_ok=True)       # the letter is re-rendered to the same path: never count a stale PDF
    try:
        proc = popen(command(exe, docx_path, _profile_uri()), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    except OSError as exc:
        return None, f"PDF conversion failed (LibreOffice: {exc}). The .docx is still available."
    try:
        _, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        proc.communicate()
        return None, f"PDF conversion took longer than {timeout:.0f} s and was stopped. The .docx is still available."
    if proc.returncode == 0 and pdf.exists():
        return pdf, None
    detail = (err or b"").decode("utf-8", "replace").strip()[-300:] or f"exit code {proc.returncode}"
    return None, f"PDF conversion failed (LibreOffice: {detail}). The .docx is still available."
