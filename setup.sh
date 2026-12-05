#!/usr/bin/env bash
# Job Hunter AI - one-time installer for Linux (the Linux counterpart of Setup.bat).
# Safe to run again: it only adds what is missing. Asks before installing other programs.
# Never uses sudo itself: when a system package is missing it prints the command for you.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

step() { printf '\n\033[36m==> %s\033[0m\n' "$1"; }
ok()   { printf '    \033[32m[OK]\033[0m %s\n' "$1"; }
warn() { printf '    \033[33m[!]\033[0m  %s\n' "$1"; }
ask()  { local a; read -r -p "    $1 (y/n) " a || true; [[ "$a" =~ ^([yYjJsS]|yes|ja|si)$ ]]; }
pkg_hint() {   # pkg_hint <apt packages> <dnf packages> <pacman packages>
    if command -v apt-get >/dev/null; then echo "sudo apt install $1"
    elif command -v dnf >/dev/null; then echo "sudo dnf install $2"
    elif command -v pacman >/dev/null; then echo "sudo pacman -S $3"
    else echo "install: $1 (names differ by distribution)"; fi
}

echo "Job Hunter AI - setup"
echo "This installs the program in this folder and then opens the setup wizard in your browser."

# 1. Python 3.12+
step "Checking Python"
python=""
for cand in python3.14 python3.13 python3.12 python3; do
    if command -v "$cand" >/dev/null && "$cand" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
        python="$cand"; ok "$("$cand" --version)"; break
    fi
done
if [[ -z "$python" ]]; then
    warn "Python 3.12 or newer is not installed (Debian 12, Ubuntu 22.04 and Raspberry Pi OS ship older ones)."
    warn "Ubuntu 24.04 / Debian 13 / Fedora: $(pkg_hint python3 python3 python)"
    warn "Older systems: install uv (https://docs.astral.sh/uv/) and run: uv python install 3.12"
    exit 1
fi

# 2. Program and its libraries in .venv
step "Installing Job Hunter (a few minutes the first time)"
if [[ ! -x .venv/bin/python ]]; then
    if ! "$python" -m venv .venv; then
        rm -rf .venv
        ver="$("$python" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
        warn "Python's venv module is missing. Install it, then run this script again:"
        warn "$(pkg_hint "python${ver}-venv" python3 python)"
        exit 1
    fi
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e .
ok "installed"

# 3. Claude Code (uses your Claude subscription)
step "Checking Claude Code"
if command -v claude >/dev/null || [[ -x "$HOME/.local/bin/claude" ]]; then
    ok "Claude Code found"
else
    warn "Claude Code is not installed. Job Hunter uses it to reach your Claude subscription."
    if ask "Install Claude Code now with Anthropic's official installer?"; then
        curl -fsSL https://claude.ai/install.sh | bash
        export PATH="$HOME/.local/bin:$PATH"
    else
        warn "Install it later from https://claude.com/claude-code - the wizard will remind you."
    fi
fi
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]] && [[ -x "$HOME/.local/bin/claude" ]]; then
    warn "Add ~/.local/bin to your PATH (e.g. in ~/.bashrc) so you can run 'claude' in a terminal."
fi

# 4. LibreOffice and the Carlito font (only for PDFs)
step "Checking LibreOffice (for PDFs)"
if command -v soffice >/dev/null || command -v libreoffice >/dev/null; then
    ok "LibreOffice found (CVs and letters also as PDF)"
else
    warn "LibreOffice not found: CVs and letters are created as Word files only (no PDF)."
    warn "To get PDFs: $(pkg_hint libreoffice-writer libreoffice-writer libreoffice-fresh)"
fi
if ! fc-list 2>/dev/null | grep -qi carlito; then
    warn "Font Carlito not found: PDFs will not have the same layout as Word."
    warn "Install it: $(pkg_hint fonts-crosextra-carlito google-carlito-fonts ttf-carlito)"
fi

# 5. Menu/Desktop icon and the wizard
step "Creating the menu and Desktop icon"
.venv/bin/vjh shortcut || warn "No icon created (see the message above). Start the dashboard with: .venv/bin/vjh dashboard"
step "Opening the setup wizard in your browser"
echo "    Keep this terminal open while you use the wizard. Close it (or press Ctrl+C) to stop the dashboard."
exec .venv/bin/vjh setup
