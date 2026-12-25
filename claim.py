#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board (commentaire ou corps de PR)
import json
import os
import re
from pathlib import Path

import requests  # noqa: F401 — exposé pour les tests (monkeypatch claim.requests)

import gh
import notify
import payments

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
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")


def comment(issue_number, body):
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        HEADERS,
        {"body": body},
    )


def gh_get(url, params=None):
    return gh.get_json(url, HEADERS, params=params)


def assign(issue_number, user):
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees",
        HEADERS,
        {"assignees": [user]},
    )


def issue_comments(issue_number):
    return gh_get(f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments", params={"per_page": 100})


def original_claimant(issue_number):
    """Premier réclamant enregistré par le bot sur l'issue, sinon None."""
    for item in issue_comments(issue_number):
        match = CLAIMED_RX.search(item.get("body") or "")
        if match:
            return match.group(1)
    return None


def has_comment(issue_number, *needles):
    comments = issue_comments(issue_number)
    return any(needle in (item.get("body") or "") for item in comments for needle in needles)


def claim_issue(issue, user, source=""):
    """Assigne la prime à `user`, pose le label claimed et réclame la commission."""
    labels = [label["name"] for label in issue.get("labels", [])]
    if "bounty" not in labels:
        return
    # Prime fermée ou écartée au tri : aucune réclamation (le sweep /claim du 24/12 a assigné
    # 11 issues fermées d'un coup, dont des primes déjà annulées → commissions fantômes).
    if issue.get("state", "open") != "open" or "wontfix" in labels:
        return
    assignee = (issue.get("assignee") or {}).get("login")
    if "claimed" in labels:
        owner = original_claimant(issue["number"]) or assignee
        if owner and owner.lower() == user.lower():
            if not assignee:
                assign(issue["number"], user)  # répare l'assignation manquante
            return  # idempotent : déjà réclamée par ce dev
        if not owner:
            # label claimed sans assigné ni historique → on assigne le réclamant
            assign(issue["number"], user)
            return
        if not assignee:
            assign(issue["number"], owner)
        comment(issue["number"], f"Already claimed by @{owner}.")
        return

    assign(issue["number"], user)
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/labels",
        HEADERS,
        {"labels": ["claimed"]},
    )

    cfg = payments.load_config()
    rate = float(cfg.get("commission_rate", 0.10))
    match = re.search(r"\$([\d.]+)", issue["title"])
    amount = float(match.group(1)) if match else 0.0
    commission = round(amount * rate, 2)
    message = (
        f"✅ **@{user}** claimed this bounty" + (f" ({source})" if source else "") + ".\n"
        + payments.instructions(commission, cfg, lead=f"Broker fee ({int(rate * 100)}%)")
        + "\nThe bounty is yours once the PR is merged."
    )
    comment(issue["number"], message)
    notify.telegram(f"Claim #{issue['number']}: @{user} took the ${amount:g} bounty (fee ${commission:g}).")


def reconcile_assignees():
    """Répare les assignations : une prime claimed doit être assignée à son premier réclamant."""
    issues = gh_get(f"{API}/repos/{BOARD_REPO}/issues", params={"state": "open", "per_page": 100})
    for issue in issues:
        if issue.get("pull_request"):
            continue
        labels = [label["name"] for label in issue.get("labels", [])]
        if "bounty" not in labels or "claimed" not in labels:
            continue
        owner = original_claimant(issue["number"])
        if not owner:
            continue
        assignee = (issue.get("assignee") or {}).get("login")
        if assignee and assignee.lower() == owner.lower():
            continue
        assign(issue["number"], owner)
        updated = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}")
        new_assignee = (updated.get("assignee") or {}).get("login")
        if new_assignee and new_assignee.lower() == owner.lower():
            if assignee and not has_comment(issue["number"], "Assignee fixed"):
                comment(issue["number"], f"Assignee fixed: @{owner} (first claimant).")
        elif not has_comment(
            issue["number"], "cannot be assigned yet", "n'est pas encore assignable"
        ):
            comment(
                issue["number"],
                f"@{owner} claimed this bounty first but cannot be assigned yet (invite pending). "
                "The assignee will be fixed once they accept the invite or comment on the issue.",
            )


def reconcile():
    """Rattrape les /claim non traités (corps de PR ou commentaires de PR) — idempotent."""
    reconcile_assignees()
    prs = gh_get(f"{API}/repos/{BOARD_REPO}/pulls", params={"state": "open", "per_page": 100})
    for pr in prs:
        body = pr.get("body") or ""
        match = CLAIM_RX.search(body)
        if match:
            issue = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{match.group(1)}")
            claim_issue(issue, pr["user"]["login"], source=f"PR #{pr['number']}")
            continue
        for item in issue_comments(pr["number"]):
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
