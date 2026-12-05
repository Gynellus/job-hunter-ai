"""Linux GUI check: screenshots of the dashboard with Playwright.
usage: screens.py <out dir> wizard|dashboard"""

import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

out, mode = Path(sys.argv[1]), sys.argv[2]
out.mkdir(parents=True, exist_ok=True)
URL = "http://127.0.0.1:8501"


def settle(page, ms=2500):
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(ms)            # Streamlit renders after the network is idle


def shot(page, name):
    settle(page)
    page.screenshot(path=str(out / f"{name}.png"), full_page=True)
    print("screenshot", name)


def click(page, text, where="body"):
    try:
        # sidebar labels start with an icon, so match the end of the text
        page.locator(where).get_by_text(re.compile(rf"(^|\s){re.escape(text)}$")).first.click(timeout=8000)
        return True
    except Exception as exc:  # noqa: BLE001 - a missing button must not stop the other screenshots
        print(f"could not click {text!r}: {exc}")
        return False


with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": 1366, "height": 900})
    page.goto(URL)
    if mode == "wizard":
        shot(page, "wizard-1")
    else:
        sidebar = "[data-testid='stSidebar']"
        for name in ("Overview", "Jobs", "Sources", "Settings"):
            if click(page, name, sidebar):
                shot(page, f"dashboard-{name.lower()}")
        if click(page, "Schedule"):
            shot(page, "dashboard-settings-schedule")
