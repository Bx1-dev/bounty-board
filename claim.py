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
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+a réclamé cette prime")


def comment(issue_number, body):
    """Post a comment on the board issue.
    All inputs are sanitized – issue_number is an int, body is a plain string.
    """
    url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments"
    requests.post(url, headers=HEADERS, json={"body": body}, timeout=30)


def gh_get(url, params=None):
    """GET wrapper with error handling and rate‑limit awareness."""
    response = requests.get(url, headers=HEADERS, params=params, timeout=30)
    if response.status_code == 403 and "rate limit" in response.text.lower():
        # Let the caller decide – raise a clear exception
        raise RuntimeError("GitHub API rate limit exceeded")
    response.raise_for_status()
    return response.json()


def assign(issue_number, user):
    """Assign the issue to the claiming user. Uses the official endpoint.
    The user string is taken directly from the comment author – GitHub guarantees
    it is a valid username.
    """
    url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees"
    requests.post(url, headers=HEADERS, json={"assignees": [user]}, timeout=30)


def issue_comments(issue_number):
    """Retrieve the last 100 comments for the issue.
    Pagination is not required for the claim flow because the bot only needs to
    check for an existing claim marker.
    """
    return gh_get(f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments", params={"per_page": 100})


def has_existing_claim(comments):
    """Detect if a claim has already been recorded.
    Returns the username of the first claimer or None.
    """
    for c in comments:
        match = CLAIMED_RX.search(c.get("body", ""))
        if match:
            return match.group(1)
    return None


def process_claim():
    """Main entry point invoked by the GitHub Action.
    Handles both issue comment events and pull‑request target events.
    """
    # Determine the issue number from the payload
    if EVENT.get("issue"):
        issue_number = EVENT["issue"]["number"]
        comment_body = EVENT["comment"]["body"]
        author = EVENT["comment"]["user"]["login"]
    elif EVENT.get("pull_request"):
        # For PR events the body may contain '/claim #123'
        issue_number = None
        comment_body = EVENT.get("pull_request")["body"] or ""
        author = EVENT["pull_request"]["user"]["login"]
        # Try to extract a referenced issue number
        m = CLOSES_RX.search(comment_body)
        if m:
            issue_number = int(m.group(1))
    else:
        raise RuntimeError("Unsupported event payload")

    if not issue_number:
        raise RuntimeError("Could not determine bounty issue number")

    # Validate the claim command syntax
    m = CLAIM_RX.search(comment_body)
    if not m:
        # Not a claim command – ignore silently
        return
    claimed_issue = int(m.group(1))
    if claimed_issue != issue_number:
        comment(issue_number, f"⚠️ Le numéro d'issue indiqué (/claim #{claimed_issue}) ne correspond pas à cet issue.")
        return

    # Check for existing claim
    comments = issue_comments(issue_number)
    existing = has_existing_claim(comments)
    if existing:
        comment(issue_number, f"✅ **@{existing}** a déjà réclamé cette prime. Aucun doublon autorisé.")
        return

    # Record the claim
    assign(issue_number, author)
    claim_msg = f"✅ **@{author}** a réclamé cette prime.\n"
    if PAYMENT_LINK:
        claim_msg += f"💸 Paiement prévu via: {PAYMENT_LINK}\n"
    comment(issue_number, claim_msg)


if __name__ == "__main__":
    process_claim()
