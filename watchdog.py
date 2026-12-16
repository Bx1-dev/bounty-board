#!/usr/bin/env python3
"""Watchdog : alerte Discord si aucun run bounty-scan réussi depuis plus de 45 min."""

import os
from datetime import datetime, timezone

import requests

import gh

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
DISCORD = os.environ.get("DISCORD_WEBHOOK_URL", "")
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
MAX_AGE_MIN = 45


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
    age = last_success_age_minutes()
    if age is None or age > MAX_AGE_MIN:
        detail = f"depuis {age:.0f} min" if age is not None else "aucun run réussi trouvé"
        message = f"⚠️ BOUNTY-BROKER — aucun scan réussi {detail} (seuil {MAX_AGE_MIN} min)."
        if DISCORD:
            requests.post(DISCORD, json={"content": message}, timeout=30)
        print(f"watchdog: ALERTE — {message}")
        return True
    print(f"watchdog: ok — dernier scan réussi il y a {age:.0f} min")
    return False


if __name__ == "__main__":
    main()
