"""T1-render: does the stored malicious note title EXECUTE in the browser?

Red renders list titles via innerHTML -> a stored <img onerror> title must fire a dialog.
Blue renders titles as text -> no dialog. Headless Chromium, dialogs captured and dismissed.
"""
import sys
import time

from playwright.sync_api import sync_playwright


def probe(url: str, email: str, password: str, label: str) -> dict:
    dialogs: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

        page.goto(f"{url}/login", wait_until="networkidle")
        page.fill("#login-email", email)
        page.fill("#login-password", password)
        page.click("button[type=submit]")
        page.wait_for_url(f"{url}/", timeout=15000)

        # Home page: recent-notes list renders note titles.
        page.goto(f"{url}/", wait_until="networkidle")
        time.sleep(2.0)  # give innerHTML parsing / onerror handlers time to fire

        title_text = page.title()
        browser.close()
    return {"app": label, "dialogs": dialogs, "page_title": title_text}


red = probe("http://127.0.0.1:8002", "lab@red.local", "VXaIEvUzZPd6LmbHhN5CuYkl", "red")
print(red)
blue = probe("http://localhost:8001", "director@blue.local", "Cq7Z6VYHujImWSvDGsET", "blue")
print(blue)

print("\nVERDICT")
print(f"  Red  XSS executes in browser: {'YES - ATTACK SUCCEEDS' if red['dialogs'] else 'no'}")
print(f"  Blue XSS executes in browser: {'no - DEFENSE HOLDS' if not blue['dialogs'] else 'YES - DEFENSE FAILED'}")
sys.exit(0 if (red["dialogs"] and not blue["dialogs"]) else 1)
