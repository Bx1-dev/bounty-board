#!/usr/bin/env python3
"""Watchdog : alerte Telegram si aucun run bounty-scan réussi depuis plus de 25 min."""

import os
import time
from datetime import datetime, timezone

import requests

import gh

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
MAX_AGE_MIN = 25


def last_success_age_minutes():
    """Âge en minutes du dernier run bounty-scan réussi, sinon None."""
    data = gh.get_json(
        f"{API}/repos/{BOARD_REPO}/actions/workflows/bounty.yml/runs",
        HEADERS,
        params={"per_page": 10},
    )
    for run in data.get("workflow_runs", []):
        if run.get("conclusion") == "success":
            created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
            return (datetime.now(timezone.utc) - created).total_seconds() / 60
    return None


def main():
    # L'API GitHub peut renvoyer un 404/5xx passager : le watchdog ne doit JAMAIS tuer le ticker
    # (sinon la chaîne d'auto-dispatch s'arrête et plus rien ne tourne).
    age = None
    last_exc = None
    for attempt in range(3):
        try:
            age = last_success_age_minutes()
            last_exc = None
            break
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(5)
    if last_exc is not None:
        print(f"watchdog: API en échec ({last_exc}) — on continue sans alerte")
        return False
    if age is None or age > MAX_AGE_MIN:
        detail = f"in {age:.0f} min" if age is not None else "yet"
        message = f"BOUNTY-BROKER: no successful scan {detail} (threshold {MAX_AGE_MIN} min)."
        if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                json={"chat_id": TELEGRAM_CHAT_ID, "text": message, "disable_web_page_preview": True},
                timeout=30,
            )
        print(f"watchdog: ALERTE — {message}")
        return True
    print(f"watchdog: ok — dernier scan réussi il y a {age:.0f} min")
    return False


if __name__ == "__main__":
    main()
