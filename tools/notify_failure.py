#!/usr/bin/env python3
"""Alerte Telegram d'échec de workflow — anti-rafale : une seule alerte par heure et par workflow.

Sans garde-fou, chaque run en échec envoie un message : une boucle qui plante
(ticker toutes les 2 min, dispatch en rafale) noie le chat Telegram.
Règle : alerter seulement si aucun autre run du même workflow n'a déjà échoué
dans l'heure qui précède le run courant. Le premier échec d'une rafale parle,
les suivants se taisent ; au pire 1 message par workflow et par heure.

Variables d'environnement (fournies par le workflow appelant) :
  GITHUB_TOKEN, BOARD_REPO, WORKFLOW_FILE, GITHUB_RUN_ID,
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # racine du dépôt : module gh

import gh  # noqa: E402

API = "https://api.github.com"
TOKEN = os.environ.get("GITHUB_TOKEN", "")
BOARD_REPO = os.environ.get("BOARD_REPO", "")
WORKFLOW_FILE = os.environ.get("WORKFLOW_FILE", "")
RUN_ID = os.environ.get("GITHUB_RUN_ID", "")
SERVER_URL = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
WINDOW_MIN = int(os.environ.get("NOTIFY_WINDOW_MIN", "60"))
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}


def _parse(value):
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def _order(run):
    return (run.get("created_at") or "", run.get("id") or 0)


def should_alert(runs, current_id, window_min=WINDOW_MIN):
    """Vrai si le run courant est le premier échec de sa fenêtre (aucun échec plus ancien récent).

    Fail-open : run courant absent de la liste ou date illisible → on alerte.
    """
    current = next((run for run in runs or [] if str(run.get("id")) == str(current_id)), None)
    if current is None:
        return True
    created = _parse(current.get("created_at"))
    if created is None:
        return True
    floor = created - timedelta(minutes=window_min)
    for run in runs:
        if str(run.get("id")) == str(current_id) or run.get("conclusion") != "failure":
            continue
        if _order(run) >= _order(current):  # plus récent ou simultané : ce n'est pas un aîné
            continue
        when = _parse(run.get("created_at"))
        if when is not None and when >= floor:
            return False
    return True


def alert_text(name):
    return f"BOUNTY-BROKER: {name} run failed: {SERVER_URL}/{BOARD_REPO}/actions/runs/{RUN_ID}"


def send(text):
    if not (TELEGRAM_TOKEN and TELEGRAM_CHAT_ID):
        print("notify_failure: Telegram non configuré — alerte ignorée")
        return False
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "disable_web_page_preview": True},
            timeout=30,
        )
    except requests.RequestException as exc:
        print(f"notify_failure: envoi impossible ({type(exc).__name__})")
        return False
    ok = 200 <= getattr(resp, "status_code", 0) < 300
    print(f"notify_failure: {'envoyée' if ok else 'refusée'} — {text}")
    return ok


def main():
    if not (TELEGRAM_TOKEN and TELEGRAM_CHAT_ID):
        print("notify_failure: Telegram non configuré — rien à envoyer")
        return False
    runs = []
    if TOKEN and BOARD_REPO and WORKFLOW_FILE:
        try:
            data = gh.get_json(
                f"{API}/repos/{BOARD_REPO}/actions/workflows/{WORKFLOW_FILE}/runs",
                HEADERS,
                params={"per_page": 30},
            )
            runs = data.get("workflow_runs", []) if isinstance(data, dict) else []
        except Exception as exc:  # lecture impossible → fail-open, l'alerte passe
            print(f"notify_failure: runs illisibles ({type(exc).__name__}) — alerte maintenue")
    current = next((run for run in runs if str(run.get("id")) == str(RUN_ID)), None)
    name = (current or {}).get("name") or WORKFLOW_FILE.removesuffix(".yml") or "workflow"
    if RUN_ID and not should_alert(runs, RUN_ID):
        print(f"notify_failure: rafale en cours sur {name} (échec < {WINDOW_MIN} min) — alerte supprimée")
        return False
    return send(alert_text(name))


if __name__ == "__main__":
    main()
