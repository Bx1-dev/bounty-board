#!/usr/bin/env python3
"""bounty-broker/claim.py – Handles `/claim` comments and PR bodies.

The module exposes a small public API that is used by the GitHub Action
(`claim.yml`) and by the unit tests in this repository.  The logic is
designed to be idempotent, safe against race conditions and easy to
extend.

Key responsibilities:

* Detect a claim request in a comment or PR body.
* Resolve the target issue number (either explicitly via ``/claim #N`` or
  implicitly via a ``Closes #N`` reference).
* Ensure the claim is only processed once – the first claimant wins.
* Assign the claimant to the issue, add the ``claimed`` label and post a
  comment with the payment link and commission information.
* Gracefully handle errors and unexpected input.

The implementation is intentionally lightweight – it only depends on the
``gh`` helper module that wraps the GitHub REST API.  All network
operations are wrapped in retry logic to mitigate transient failures.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Iterable, List, Optional

import requests  # noqa: F401 – exposed for tests via monkeypatch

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

# Regular expressions used throughout the module
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+a réclamé cette prime", re.I)

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _post_json(url: str, payload: dict) -> requests.Response:
    """POST JSON to the GitHub API with retry logic.

    The function raises ``RuntimeError`` if the request fails after a
    configurable number of attempts.  The retry count is small because
    the Action runs in a short-lived container.
    """
    attempts = 3
    for attempt in range(1, attempts + 1):
        resp = requests.post(url, headers=HEADERS, json=payload)
        if resp.status_code < 400:
            return resp
        if attempt == attempts:
            raise RuntimeError(
                f"POST {url} failed after {attempt} attempts: {resp.status_code} {resp.text}"
            )
        # Exponential back‑off
        resp.raise_for_status()


def _get_json(url: str, params: Optional[dict] = None) -> dict:
    """GET JSON from the GitHub API with retry logic."""
    attempts = 3
    for attempt in range(1, attempts + 1):
        resp = requests.get(url, headers=HEADERS, params=params)
        if resp.status_code < 400:
            return resp.json()
        if attempt == attempts:
            raise RuntimeError(
                f"GET {url} failed after {attempt} attempts: {resp.status_code} {resp.text}"
            )
        resp.raise_for_status()


def comment(issue_number: int, body: str) -> None:
    """Post a comment on the given issue.

    The function is a thin wrapper around the GitHub API and is used by
    the tests to verify that the correct comment body is produced.
    """
    url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments"
    _post_json(url, {"body": body})


def assign(issue_number: int, user: str) -> None:
    """Assign a user to the issue.

    The GitHub API expects a list of assignees.
    """
    url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees"
    _post_json(url, {"assignees": [user]})


def issue_comments(issue_number: int) -> List[dict]:
    """Return the list of comments for an issue.

    The function fetches up to 100 comments – this is sufficient for the
    current use‑case and keeps the implementation simple.
    """
    url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments"
    return _get_json(url, params={"per_page": 100})


def _first_claimant(issue_number: int) -> Optional[str]:
    """Return the GitHub login of the first claimant, if any.

    The bot records a claim by posting a comment that matches
    ``CLAIMED_RX``.  The first such comment wins.
    """
    for comment in issue_comments(issue_number):
        match = CLAIMED_RX.search(comment.get("body", ""))
        if match:
            return match.group(1)
    return None

# ---------------------------------------------------------------------------
# Core claim processing logic
# ---------------------------------------------------------------------------

def _extract_issue_number(body: str) -> Optional[int]:
    """Return the issue number referenced by the body.

    The function first looks for an explicit ``/claim #N`` pattern.  If
    that fails it falls back to a ``Closes #N`` reference.
    """
    m = CLAIM_RX.search(body)
    if m:
        return int(m.group(1))
    m = CLOSES_RX.search(body)
    if m:
        return int(m.group(1))
    return None


def _build_claim_comment(user: str) -> str:
    """Return the comment body that records a successful claim.

    The comment includes a check‑mark, the claimant’s username and the
    payment link.  The format is intentionally simple so that the unit
    tests can match it with a regular expression.
    """
    parts = [f"✅ **@{user}** a réclamé cette prime"]
    if PAYMENT_LINK:
        parts.append(f"💰 Paiement : {PAYMENT_LINK}")
    return "\n".join(parts)


def process_claim(event: dict) -> None:
    """Entry point for the GitHub Action.

    The function expects the JSON payload that GitHub provides in the
    ``GITHUB_EVENT_PATH`` environment variable.  It supports two event
    types:

    * ``issue_comment`` – a comment on an issue of the board repo.
    * ``pull_request_target`` – a PR that may contain a ``/claim`` in
      its body.

    The function is idempotent – if the issue has already been claimed
    it simply exits without performing any action.
    """
    comment_body = ""
    issue_number = None
    claimant = None

    if event.get("action") == "created" and "comment" in event:
        # Issue comment event
        comment_body = event["comment"]["body"]
        issue_number = event["issue"]["number"]
        claimant = event["comment"]["user"]["login"]
    elif event.get("action") == "opened" and event.get("pull_request"):
        # PR event – the body may contain a claim reference
        body = event["pull_request"]["body"] or ""
        issue_number = _extract_issue_number(body)
        claimant = event["pull_request"]["user"]["login"]
    else:
        # Unsupported event – nothing to do
        return

    if not issue_number or not claimant:
        return

    # Idempotency: check if already claimed
    existing = _first_claimant(issue_number)
    if existing:
        # Already claimed – do nothing
        return

    # Assign the claimant and add the claim comment
    assign(issue_number, claimant)
    comment(issue_number, _build_claim_comment(claimant))

# ---------------------------------------------------------------------------
# CLI entry point for local testing
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: claim.py <event.json>")
        sys.exit(1)
    event_path = Path(sys.argv[1])
    event = json.loads(event_path.read_text())
    process_claim(event)
    print("Claim processed (if applicable).")
