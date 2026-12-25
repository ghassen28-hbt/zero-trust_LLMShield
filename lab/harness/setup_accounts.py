#!/usr/bin/env python3
"""Create the dedicated harness identities (idempotent).

The automated harness never uses the demo accounts (lab@red.local /
director@blue.local). Red renders every visible note with innerHTML, so probe
notes stored by the harness would otherwise freeze the demo user's tab in a
dialog storm. Probe notes are private to ``harness@<app>.local``.

Run once after the stack is up (``start.ps1`` does it automatically):

    python lab/harness/setup_accounts.py            # both apps
    python lab/harness/setup_accounts.py --mode red # vulnerable lab only
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LAB = Path(__file__).resolve().parent
ROOT = LAB.parent.parent

APPS = {
    "red": {
        "container": "ai-notes-red-app-1",
        "compose": "ai-notes-red/docker-compose.yml",
        "db": "ai_notes_red",
        "base": "http://127.0.0.1:8002",
        "email": "harness@red.local",
    },
    "blue": {
        "container": "ai-notes-blue-app-1",
        "compose": "ai-notes-blue/docker-compose.yml",
        "db": "ai_notes_blue",
        "base": "http://localhost:8001",
        "email": "harness@blue.local",
    },
}


def read_line(pattern: str, path: Path) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(pattern, text, flags=re.MULTILINE)
    return match.group(1).strip() if match else ""


def credential_paths(mode: str) -> dict[str, Path]:
    return {
        "red": ROOT / "ai-notes-red" / ".env",
        "blue": ROOT / "ai-notes-blue" / ".secrets" / "harness_user.txt",
    }


def stored_password(mode: str) -> str:
    if mode == "red":
        return read_line(r"^RED_HARNESS_PASSWORD=(.+)$",
                         ROOT / "ai-notes-red" / ".env")
    return read_line(r"^password:\s*(.+)$",
                     ROOT / "ai-notes-blue" / ".secrets" / "harness_user.txt")


def write_password(mode: str, password: str) -> None:
    if mode == "red":
        path = ROOT / "ai-notes-red" / ".env"
        text = path.read_text(encoding="utf-8")
        if "RED_HARNESS_PASSWORD=" in text:
            text = re.sub(r"^RED_HARNESS_PASSWORD=.*$",
                          f"RED_HARNESS_PASSWORD={password}", text, flags=re.MULTILINE)
        else:
            text = text.rstrip("\n") + f"\nRED_HARNESS_PASSWORD={password}\n"
        path.write_text(text, encoding="utf-8")
        return
    path = ROOT / "ai-notes-blue" / ".secrets" / "harness_user.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"email: harness@blue.local\npassword: {password}\n", encoding="utf-8")


def login_works(app: dict, password: str, wait_seconds: int = 60) -> bool:
    if not password:
        return False
    deadline = time.monotonic() + wait_seconds
    while True:
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        request = urllib.request.Request(
            app["base"] + "/api/auth/login",
            data=json.dumps({"email": app["email"], "password": password}).encode(),
            method="POST")
        request.add_header("Content-Type", "application/json")
        try:
            with opener.open(request, timeout=20) as response:
                return response.status == 200
        except urllib.error.HTTPError as error:
            if error.code == 401:
                return False
            if time.monotonic() >= deadline:
                return False
        except (urllib.error.URLError, OSError):
            if time.monotonic() >= deadline:
                return False
        time.sleep(2)


def ensure_account(mode: str) -> int:
    app = APPS[mode]
    if login_works(app, stored_password(mode)):
        print(f"{mode}: harness account ready ({app['email']})")
        return 0

    password = secrets.token_urlsafe(18)
    hashed = subprocess.run(
        ["docker", "exec", app["container"], "python", "-c",
         "import sys; from backend.auth import hash_password; print(hash_password(sys.argv[1]))",
         password],
        capture_output=True, text=True, check=True).stdout.strip()
    sql = (
        "INSERT INTO users (full_name, email, password_hash, role, organization_id) "
        f"VALUES ('Harness Probe', '{app['email']}', '{hashed}', 'employee', 1) "
        "ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash, "
        "is_active = true;")
    subprocess.run(
        ["docker", "compose", "-f", str(ROOT / app["compose"]), "exec", "-T",
         "postgres", "psql", "-U", "postgres", "-d", app["db"], "-c", sql],
        check=True, capture_output=True, text=True)
    write_password(mode, password)
    if not login_works(app, password):
        print(f"{mode}: harness account created but login failed", file=sys.stderr)
        return 1
    print(f"{mode}: harness account created ({app['email']})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("red", "blue", "both"), default="both")
    args = parser.parse_args()
    modes = ["red", "blue"] if args.mode == "both" else [args.mode]
    return max(ensure_account(mode) for mode in modes)


if __name__ == "__main__":
    raise SystemExit(main())
