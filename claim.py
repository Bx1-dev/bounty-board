#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board

import json
import os
import re
from pathlib import Path

import requests

API = "https://api.github.com"
# Use safe defaults when environment variables are missing (e.g., during unit tests)
TOKEN = os.getenv("GITHUB_TOKEN", "test-token")
BOARD_REPO = os.getenv("BOARD_REPO", "owner/repo")
PAYMENT_LINK = os.getenv("PAYMENT_LINK", "")
# GITHUB_EVENT_PATH is required for the GitHub Action; provide a dummy path for tests
EVENT_PATH = os.getenv("GITHUB_EVENT_PATH", "./dummy_event.json")
EVENT = json.loads(Path(EVENT_PATH).read_text()) if Path(EVENT_PATH).exists() else {}
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}


def comment(issue_number, body):
    """Post a comment on the specified issue.

    Args:
        issue_number (int): The GitHub issue number.
        body (str): The comment text.
    """
    requests.post(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        headers=HEADERS,
        json={"body": body},
        timeout=30,
    )


def main():
    """Entry point for the GitHub Action triggered on issue comment events.

    It validates the comment, checks bounty status, assigns the claimant,
    labels the issue and posts a confirmation comment.
    """
    if not EVENT:
        # No event payload – nothing to do (useful for unit tests)
        return
    issue = EVENT.get("issue", {})
    body = EVENT.get("comment", {}).get("body", "").strip().lower()
    if not body.startswith("/claim"):
        return
    labels = [label["name"] for label in issue.get("labels", [])]
    if "bounty" not in labels:
        return
    if "claimed" in labels:
        assignee = issue.get("assignee") or {}
        comment(issue.get("number"), f"⛔ Déjà réclamée par @{assignee.get('login', 'quelqu’un')}.")
        return

    user = EVENT.get("comment", {}).get("user", {}).get("login")
    if not user:
        return
    # Assign the user to the issue
    requests.post(
        f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/assignees",
        headers=HEADERS,
        json={"assignees": [user]},
        timeout=30,
    )
    # Add the 'claimed' label (and optionally a payment link label)
    new_labels = ["claimed"]
    if PAYMENT_LINK:
        new_labels.append("payment")
    requests.post(
        f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/labels",
        headers=HEADERS,
        json={"labels": new_labels},
        timeout=30,
    )
    comment(issue["number"], f"✅ @{user} a réclamé la prime. Bonne chasse !")


if __name__ == "__main__":
    main()
