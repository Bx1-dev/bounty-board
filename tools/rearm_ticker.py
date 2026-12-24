#!/usr/bin/env python3
"""Réarme la chaîne du ticker quand elle est morte.

Le cron GitHub ne déclenche rien sur ce dépôt : la cadence reposait sur une chaîne
auto-entretenue de runs `ticker` (chaque run dispatche le suivant). Si un maillon
casse (workflow désactivé, dispatch perdu), plus aucun scan ne part et rien ne le
signale. Appelé par bounty-scan à chaque passage : si aucun run ticker n'est actif
ni récent, on rallume la mèche. Ne fait jamais échouer le job.
"""

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # racine du dépôt : module gh

import gh

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
FRESH_MIN = 10
ACTIVE = {"in_progress", "queued", "waiting", "requested", "pending"}


def ticker_alive(runs, now=None):
    """Vrai si un run ticker est actif ou créé il y a moins de FRESH_MIN minutes."""
    now = now or datetime.now(timezone.utc)
    for run in runs or []:
        if run.get("status") in ACTIVE:
            return True
        created = run.get("created_at")
        if not created:
            continue
        age_min = (now - datetime.fromisoformat(created.replace("Z", "+00:00"))).total_seconds() / 60
        if age_min < FRESH_MIN:
            return True
    return False


def main():
    """Dispatch ticker.yml si sa chaîne est morte. Retourne True si dispatché."""
    try:
        data = gh.get_json(
            f"{API}/repos/{BOARD_REPO}/actions/workflows/ticker.yml/runs",
            HEADERS,
            params={"per_page": 10},
        )
        if ticker_alive(data.get("workflow_runs", [])):
            print("rearm: ticker vivant — rien à faire")
            return False
        resp = gh.post_json(
            f"{API}/repos/{BOARD_REPO}/actions/workflows/ticker.yml/dispatches",
            HEADERS,
            {"ref": "main"},
        )
        print(f"rearm: ticker mort — dispatch envoyé ({getattr(resp, 'status_code', '?')})")
        return True
    except Exception as exc:  # garde-fou : ne jamais casser le scan
        print(f"rearm: échec ignoré ({type(exc).__name__}: {exc})")
        return None


if __name__ == "__main__":
    main()
