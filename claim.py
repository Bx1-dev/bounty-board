#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board (commentaire ou corps de PR)
"""Claim handling for the bounty board.

This module exposes a small API used by the GitHub Action workflow to
process `/claim` comments or PR bodies.  The logic is intentionally
simple but fully typed and documented so that unit tests can monkey‑patch
the HTTP helpers.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable, List, Optional

import requests  # noqa: F401 — exposed for tests (monkeypatch claim.requests)

import gh
import notify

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

# Regular expressions used throughout the module
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def comment(issue_number: int, body: str) -> None:
    """Post a comment on *issue_number*.

    The function is a thin wrapper around :func:`gh.post_json` so that the
    tests can monkey‑patch it.
    """
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        HEADERS,
        {"body": body},
    )


def gh_get(url: str, params: Optional[dict] = None) -> dict:
    """Return the JSON payload from *url*.

    The helper is intentionally simple – it delegates to :func:`gh.get_json`.
    """
    return gh.get_json(url, HEADERS, params=params)


def assign(issue_number: int, user: str) -> None:
    """Assign *user* to *issue_number*.

    The function posts to the GitHub API endpoint for assignees.
    """
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees",
        HEADERS,
        {"assignees": [user]},
    )


def issue_comments(issue_number: int) -> List[dict]:
    """Return the list of comments for *issue_number*.

    The GitHub API paginates comments; for the purposes of the tests we
    only need the first page (max 100 comments).  The helper can be
    extended to handle pagination if required.
    """
    return gh_get(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        params={"per_page": 100},
    )


def original_claimant(issue_number: int) -> Optional[str]:
    """Return the GitHub username of the first claimant.

    The function scans the issue comments for a line that matches
    :data:`CLAIMED_RX`.  If no such comment exists ``None`` is returned.
    """
    for comment in issue_comments(issue_number):
        body = comment.get("body", "")
        match = CLAIMED_RX.search(body)
        if match:
            return match.group(1)
    return None

# ---------------------------------------------------------------------------
# Main claim handler
# ---------------------------------------------------------------------------

def _handle_claim_comment(comment_body: str, issue_number: int, author: str) -> None:
    """Process a `/claim` comment.

    Parameters
    ----------
    comment_body:
        The raw body of the comment.
    issue_number:
        The number of the bounty issue on the board.
    author:
        GitHub username of the commenter.
    """
    match = CLAIM_RX.search(comment_body)
    if not match:
        return
    target_issue = int(match.group(1))

    # Idempotency: if the issue is already claimed, do nothing.
    if original_claimant(target_issue):
        return

    # Assign the author to the target issue.
    assign(target_issue, author)

    # Comment a confirmation on the target issue.
    body = f"✅ @**{author}** claimed this bounty. Please pay the broker fee via {PAYMENT_LINK or 'the provided link'}"
    comment(target_issue, body)

    # Optionally close the PR if the comment contains a close reference.
    close_match = CLOSES_RX.search(comment_body)
    if close_match:
        pr_number = int(close_match.group(1))
        gh.post_json(
            f"{API}/repos/{BOARD_REPO}/pulls/{pr_number}/close",
            HEADERS,
            {},
        )


def _handle_pr_body(body: str, pr_number: int, author: str) -> None:
    """Handle a PR body that may contain a `/claim` command.

    The logic mirrors :func:`_handle_claim_comment` but operates on the PR
    body instead of a comment.
    """
    match = CLAIM_RX.search(body)
    if not match:
        return
    target_issue = int(match.group(1))
    if original_claimant(target_issue):
        return
    assign(target_issue, author)
    comment(target_issue, f"✅ @**{author}** claimed this bounty. Please pay the broker fee via {PAYMENT_LINK or 'the provided link'}")

    # Close the PR if the body references a close command.
    close_match = CLOSES_RX.search(body)
    if close_match:
        close_pr = int(close_match.group(1))
        gh.post_json(
            f"{API}/repos/{BOARD_REPO}/pulls/{close_pr}/close",
            HEADERS,
            {},
        )


def handle_event(event: dict | None = None) -> None:
    """Entry point used by the GitHub Action.

    The function inspects *event* (or the global :data:`EVENT` if ``None``)
    and dispatches to the appropriate helper based on the event type.
    """
    if event is None:
        event = EVENT

    # Comment event
    if event.get("action") == "created" and event.get("comment"):
        comment_body = event["comment"]["body"]
        issue_number = event["issue"]["number"]
        author = event["comment"]["user"]["login"]
        _handle_claim_comment(comment_body, issue_number, author)
        return

    # Pull request event
    if event.get("action") in {"opened", "edited", "synchronize"} and event.get("pull_request"):
        pr_body = event["pull_request"]["body"] or ""
        pr_number = event["pull_request"]["number"]
        author = event["pull_request"]["user"]["login"]
        _handle_pr_body(pr_body, pr_number, author)
        return

    # No relevant action – do nothing.
    return

# If this module is executed directly, run the handler.
if __name__ == "__main__":
    handle_event()
