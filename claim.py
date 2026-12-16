#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board (commentaire ou corps de PR)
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
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)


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
            # label claimed sans assigné (ex. claim via PR) → on assigne le réclamant
            requests.post(
                f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/assignees",
                headers=HEADERS,
                json={"assignees": [user]},
                timeout=30,
            )
            return
        comment(issue["number"], f"⛔ Déjà réclamée par @{assignee}.")
        return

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
        f"✅ **@{user}** a réclamé cette prime" + (f" ({source})" if source else "") + ".\n"
        f"Commission courtier : **${commission:g}** ({int(rate * 100)} %).\n"
        + (f"{pay_label} → `{PAYMENT_LINK}`\n" if PAYMENT_LINK else "")
        + "La prime est à toi quand la PR est mergée."
    )
    comment(issue["number"], message)


def reconcile():
    """Rattrape les /claim non traités (corps de PR ou commentaires de PR) — idempotent."""
    prs = gh_get(f"{API}/repos/{BOARD_REPO}/pulls", params={"state": "open", "per_page": 100})
    for pr in prs:
        body = pr.get("body") or ""
        match = CLAIM_RX.search(body)
        if match:
            issue = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{match.group(1)}")
            claim_issue(issue, pr["user"]["login"], source=f"PR #{pr['number']}")
            continue
        comments = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{pr['number']}/comments", params={"per_page": 100})
        for item in comments:
            cbody = (item.get("body") or "").strip()
            if not cbody.lower().startswith("/claim"):
                continue
            match = CLAIM_RX.search(cbody) or CLOSES_RX.search(body)
            if not match:
                continue
            issue = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{match.group(1)}")
            claim_issue(issue, item["user"]["login"], source=f"PR #{pr['number']}")
            break


def main():
    if "comment" in EVENT:
        body = (EVENT["comment"].get("body") or "").strip()
        if not body.lower().startswith("/claim"):
            return
        user = EVENT["comment"]["user"]["login"]
        issue = EVENT["issue"]
        if issue.get("pull_request"):
            # commentaire posté sur une PR : /claim #N dans le commentaire, le corps de la PR, ou « Closes #N »
            pr_body = issue.get("body") or ""
            match = CLAIM_RX.search(body) or CLAIM_RX.search(pr_body) or CLOSES_RX.search(pr_body)
            if not match:
                return
            issue = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{match.group(1)}")
        claim_issue(issue, user)
        return

    if "pull_request" in EVENT:
        pr = EVENT["pull_request"]
        match = CLAIM_RX.search(pr.get("body") or "")
        if not match:
            return
        issue = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{match.group(1)}")
        claim_issue(issue, pr["user"]["login"], source=f"PR #{pr['number']}")
        return

    reconcile()


if __name__ == "__main__":
    main()
