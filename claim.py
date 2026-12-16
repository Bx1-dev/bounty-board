#!/usr/bin/env python3
"""bounty-broker/claim.py – Handles `/claim` commands on the bounty board.

The module exposes a :func:`handle_event` function that is invoked by the
GitHub Actions workflow.  It parses the incoming event payload, determines
whether a claim was made, checks if the bounty has already been claimed, and
if not, assigns the issue to the claimer and posts a confirmation comment.

The implementation is intentionally lightweight and testable – all external
GitHub API calls are delegated to the :mod:`gh` helper module so that the
unit tests can monkey‑patch them.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable, List, Optional

import requests  # noqa: F401 – exposed for tests

import gh

# ---------------------------------------------------------------------------
# Configuration & constants
# ---------------------------------------------------------------------------
API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "")

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

# Regexes used throughout the module
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+a réclamé cette prime", re.I)

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _post_comment(issue_number: int, body: str) -> None:
    """Post a comment to the specified issue.

    The function is intentionally tiny so that it can be monkey‑patched in
    tests.  It raises a :class:`RuntimeError` if the GitHub API returns a
    non‑200 status code.
    """
    url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments"
    resp = gh.post_json(url, HEADERS, {"body": body})
    if resp.status_code not in {200, 201}:
        raise RuntimeError(f"Failed to post comment: {resp.status_code} – {resp.text}")


def _assign_issue(issue_number: int, user: str) -> None:
    """Assign the issue to *user*.

    The function is idempotent – GitHub will simply ignore duplicate
    assignments.  It raises :class:`RuntimeError` on failure.
    """
    url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees"
    resp = gh.post_json(url, HEADERS, {"assignees": [user]})
    if resp.status_code not in {200, 201}:
        raise RuntimeError(f"Failed to assign issue: {resp.status_code} – {resp.text}")


def _get_issue_comments(issue_number: int) -> List[dict]:
    """Return the list of comments for *issue_number*.

    The helper paginates until it has retrieved all comments.  It returns a
    list of comment objects as returned by the GitHub API.
    """
    comments: List[dict] = []
    page = 1
    while True:
        url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments"
        resp = gh.get_json(url, HEADERS, params={"per_page": 100, "page": page})
        if resp.status_code != 200:
            raise RuntimeError(f"Failed to fetch comments: {resp.status_code} – {resp.text}")
        data = resp.json()
        if not data:
            break
        comments.extend(data)
        page += 1
    return comments


def _first_claimant(comments: Iterable[dict]) -> Optional[str]:
    """Return the GitHub login of the first claimant or ``None``.

    The function scans the comments in chronological order (the GitHub API
    returns them sorted by ``created_at`` ascending).  It looks for the
    ``CLAIMED_RX`` pattern.
    """
    for comment in sorted(comments, key=lambda c: c["created_at"]):
        m = CLAIMED_RX.search(comment["body"])
        if m:
            return m.group(1)
    return None

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_claim(body: str) -> Optional[int]:
    """Return the issue number claimed in *body* or ``None``.

    The function accepts both the explicit ``/claim #N`` syntax and the
    implicit ``Closes #N`` style used in pull‑request bodies.
    """
    m = CLAIM_RX.search(body)
    if m:
        return int(m.group(1))
    m = CLOSES_RX.search(body)
    if m:
        return int(m.group(1))
    return None


def handle_event(event: dict) -> None:
    """Process a GitHub event payload.

    The function is designed to be called from the GitHub Actions workflow.
    It supports the following event types:

    * ``issue_comment`` – a comment on an issue in the board repo.
    * ``pull_request_target`` – a pull request that may contain a claim in
      its body.

    If a claim is detected and the bounty has not yet been claimed, the
    function assigns the issue to the claimer and posts a confirmation
    comment.  The comment includes the payment link if configured.
    """
    # Determine the source of the claim
    if event.get("action") == "created" and event.get("comment"):
        # Issue comment
        comment_body = event["comment"]["body"]
        issue_number = event["issue"]["number"]
        claimer = event["comment"]["user"]["login"]
    elif event.get("action") == "opened" and event.get("pull_request"):
        # Pull request – look for a claim in the body
        pr_body = event["pull_request"]["body"] or ""
        issue_number = parse_claim(pr_body)
        if not issue_number:
            return  # No claim in PR body
        claimer = event["pull_request"]["user"]["login"]
    else:
        return  # Unsupported event

    if not issue_number:
        return

    # Check if already claimed
    comments = _get_issue_comments(issue_number)
    existing = _first_claimant(comments)
    if existing:
        # Already claimed – do nothing
        return

    # Assign and comment
    _assign_issue(issue_number, claimer)
    comment_body = f"✅ **@{claimer}** a réclamé cette prime."
    if PAYMENT_LINK:
        comment_body += f"\n\n💰 Paiement : {PAYMENT_LINK}"
    _post_comment(issue_number, comment_body)

# ---------------------------------------------------------------------------
# CLI entry point – used by the GitHub Actions workflow
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if not event_path:
        raise RuntimeError("GITHUB_EVENT_PATH not set")
    event = json.loads(Path(event_path).read_text())
    handle_event(event)
"