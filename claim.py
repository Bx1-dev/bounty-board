#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board
import json
import os
import re
from pathlib import Path

import requests

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "")
EVENT = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}


def comment(issue_number, body):
    requests.post(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        headers=HEADERS,
        json={"body": body},
        timeout=30,
    )


def main():
    issue = EVENT["issue"]
    body = EVENT["comment"]["body"].strip().lower()
    if not body.startswith("/claim"):
        return
    labels = [label["name"] for label in issue.get("labels", [])]
    if "bounty" not in labels:
        return
    if "claimed" in labels:
        assignee = issue.get("assignee") or {}
        comment(issue["number"], f"⛔ Déjà réclamée par @{assignee.get('login', 'quelqu’un')}.")
        return

    user = EVENT["comment"]["user"]["login"]
    requests.post(
        f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/assignees",
        headers=HEADERS,
        json={"assignees": [user]},
        timeout=30,
    )
    requests.post(
        f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/labels",
        headers=HEADERS,
        json={"labels": ["claimed"]},
        timeout=30,
    )

    cfg = json.loads(Path("config.json").read_text()) if Path("config.json").exists() else {}
    rate = float(cfg.get("commission_rate", 0.10))
    match = re.search(r"\$([\d.]+)", issue["title"])
    amount = float(match.group(1)) if match else 0.0
    commission = round(amount * rate, 2)
    network = cfg.get("payment_network", "")
    pay_label = f"Payer la commission ({network})" if network else "Payer la commission"
    message = (
        f"✅ **@{user}** a réclamé cette prime.\n"
        f"Commission courtier : **${commission:g}** ({int(rate * 100)} %).\n"
        + (f"{pay_label} → `{PAYMENT_LINK}`\n" if PAYMENT_LINK else "")
        + "La prime est à toi quand la PR est mergée."
    )
    comment(issue["number"], message)


if __name__ == "__main__":
    main()
