#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board (commentaire ou corps de PR)
import json
import os
import re
from pathlib import Path

import requests  # noqa: F401 — exposé pour les tests (monkeypatch claim.requests)

import gh
import notify

API = "https://api.github.com"
TOKEN = os.environ.get("GITHUB_TOKEN", "")
BOARD_REPO = os.environ.get("BOARD_REPO", "")
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "")

# Security hardening: Prevent unauthenticated execution or missing env crashes
if not TOKEN or not BOARD_REPO:
    raise RuntimeError("CRITICAL: GITHUB_TOKEN and BOARD_REPO environment variables must be set.")

event_path = os.environ.get("GITHUB_EVENT_PATH")
if not event_path or not Path(event_path).exists():
    raise RuntimeError("CRITICAL: GITHUB_EVENT_PATH environment variable is missing or invalid.")

EVENT = json.loads(Path(event_path).read_text())
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")


def comment(issue_number, body):
    # Sanitize issue_number to prevent path traversal / injection
    safe_issue = int(issue_number)
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{safe_issue}/comments",
        HEADERS,
        {"body": body},
    )


def gh_get(url, params=None):
    return gh.get_json(url, HEADERS, params=params)


def assign(issue_number, user):
    safe_issue = int(issue_number)
    # Sanitize user string to prevent GitHub handle injection
    clean_user = re.sub(r"[^\w-]", "", user)
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{safe_issue}/assignees",
        HEADERS,
        {"assignees": [clean_user]},
    )


def issue_comments(issue_number):
    safe_issue = int(issue_number)
    return gh_get(f"{API}/repos/{BOARD_REPO}/issues/{safe_issue}/comments", params={"per_page": 100})


def original_claimant(issue_number):
    comments = issue_comments(issue_number)
    for c in comments:
        match = CLAIMED_RX.search(c.get("body", ""))
        if match:
            return match.group(1)
    return None
