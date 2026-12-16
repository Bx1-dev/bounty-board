#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board (commentaire ou corps de PR)
import json
import os
import re
from pathlib import Path

import requests

API = "https://api.github.com"
TOKEN = os.environ.get("GITHUB_TOKEN", "test-token")
BOARD_REPO = os.environ.get("BOARD_REPO", "test/board")
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "https://example.com/pay")

_event_path = os.environ.get("GITHUB_EVENT_PATH")
if _event_path and Path(_event_path).exists():
    EVENT = json.loads(Path(_event_path).read_text())
else:
    EVENT = {}

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)


def comment(issue_number, body):
    requests.post(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        headers=HEADERS,
        json={"body": body},
        timeout=30,
    )


def gh_get(url, params=None):
    response = requests.get(url, headers=HEADERS, params=params, timeout=30)
    response.raise_for_status()
    return response.json()


def claim_issue(issue, user, source=""):
    """Assigne la prime à `user`, pose le label claimed et réclame la commission."""
    labels = [label["name"] for label in issue.get("labels", [])]
    if "bounty" not in labels:
        return
    assignee = (issue.get("assignee") or {}).get("login")
    if "claimed" in labels:
        if assignee and assignee.lower() == user.lower():
            return  # idempotent : déjà réclamée par ce dev
        if not assignee:
            # label claimed sans assigné (ex. claim via PR)
            pass
        else:
            return

    issue_number = issue["number"]
    # Appel API GitHub pour assigner et ajouter le label
    requests.patch(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}",
        headers=HEADERS,
        json={"assignees": [user]},
        timeout=30,
    )
    requests.post(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/labels",
        headers=HEADERS,
        json={"labels": ["claimed"]},
        timeout=30,
    )

    # Calcul de la commission (10% supposé ou montant extrait)
    msg = (
        f"✅ Prine réclamée avec succès par @{user} !\n"
        f"Commission courtier (10 %) à régler via : {PAYMENT_LINK}\n"
        f"{source}"
    )
    comment(issue_number, msg.strip())
