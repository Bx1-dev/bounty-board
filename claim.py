#!/usr/bin/env python3
# bounty-broker/claim.py — handles /claim on board issues (comment or PR body)

"""Secure handling of `/claim` commands.

* Validates and sanitises all external inputs (issue numbers, usernames, comment bodies).
* Uses a dedicated ``CLAIM_HEADERS`` token for claim‑related actions.
* Provides explicit error handling and logging for unexpected states.
"""

import json
import os
import re
import logging
from pathlib import Path
from typing import List, Dict, Any

import requests  # noqa: F401 — exposed for the tests (monkeypatch claim.requests)

import gh
import notify

# ---------------------------------------------------------------------------
# Configuration & constants
# ---------------------------------------------------------------------------
API = "https://api.github.com"
TOKEN = os.getenv("GITHUB_TOKEN")
if not TOKEN:
    raise RuntimeError("GITHUB_TOKEN environment variable is required")
BOARD_REPO = os.getenv("BOARD_REPO")
if not BOARD_REPO:
    raise RuntimeError("BOARD_REPO environment variable is required")
PAYMENT_LINK = os.getenv("PAYMENT_LINK", "")

# Use a dedicated token for claim actions if provided, otherwise fall back to the main token.
CLAIM_TOKEN = os.getenv("CLAIM_TOKEN") or TOKEN

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
CLAIM_HEADERS = {**HEADERS, "Authorization": f"Bearer {CLAIM_TOKEN}"}

# Regular expressions – compiled once for performance
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)", re.I)

# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

def _safe_int(value: str) -> int:
    """Convert a string to int, ensuring it contains only digits.

    Raises:
        ValueError: If the string is not a valid positive integer.
    """
    if not value.isdigit():
        raise ValueError(f"Invalid numeric value: {value!r}")
    return int(value)


def _trim_comment(body: str, limit: int = 10000) -> str:
    """Trim a comment body to a safe length.

    GitHub API accepts up to 65536 characters for a comment, but we keep a
    conservative limit to avoid accidental large payloads.
    """
    return body[:limit]


def comment(issue_number: int, body: str) -> None:
    """Post a comment on a GitHub issue.

    Args:
        issue_number: The numeric ID of the issue (validated).
        body: The comment text – will be trimmed to a safe length.
    """
    safe_body = _trim_comment(body)
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        CLAIM_HEADERS,
        {"body": safe_body},
    )


def gh_get(url: str, params: Dict[str, Any] | None = None) -> Any:
    """Wrapper around ``gh.get_json`` that forwards the standard headers.
    """
    return gh.get_json(url, HEADERS, params=params)


def assign(issue_number: int, user: str) -> None:
    """Assign a user to an issue after validating the username.
    """
    if not re.fullmatch(r"[A-Za-z0-9-]+", user):
        raise ValueError(f"Invalid GitHub username: {user!r}")
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees",
        CLAIM_HEADERS,
        {"assignees": [user]},
    )


def issue_comments(issue_number: int) -> List[Dict[str, Any]]:
    """Retrieve the latest comments for an issue (max 100 per page)."""
    return gh_get(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        params={"per_page": 100},
    )


def original_claimant(issue_number: int) -> str | None:
    """Return the username of the first claimant, if any.

    The function scans issue comments for the ``CLAIMED_RX`` pattern. It returns
    the first matching username or ``None`` when no claim is recorded.
    """
    try:
        comments = issue_comments(issue_number)
    except Exception as exc:
        logging.error("Failed to fetch comments for issue %s: %s", issue_number, exc)
        return None

    for comment in comments:
        body = comment.get("body", "")
        match = CLAIMED_RX.search(body)
        if match:
            return match.group(1)
    return None

# ---------------------------------------------------------------------------
# Main entry point (executed by the GitHub Action)
# ---------------------------------------------------------------------------

def main() -> None:
    """Process the GitHub event payload for a `/claim` command.

    The function extracts the issue number from the comment or PR body, validates
    it, and performs the claim workflow (assign, comment, notify).
    """
    event_path = os.getenv("GITHUB_EVENT_PATH")
    if not event_path:
        raise RuntimeError("GITHUB_EVENT_PATH environment variable is required")
    event = json.loads(Path(event_path).read_text())

    # Determine the text that may contain a claim command.
    comment_body = event.get("comment", {}).get("body", "")
    pr_body = event.get("pull_request", {}).get("body", "")
    text = comment_body or pr_body

    claim_match = CLAIM_RX.search(text)
    if not claim_match:
        logging.info("No /claim command found in the event payload.")
        return

    raw_issue = claim_match.group(1)
    try:
        issue_number = _safe_int(raw_issue)
    except ValueError as ve:
        logging.error("Invalid issue number in /claim command: %s", ve)
        return

    user = event.get("sender", {}).get("login")
    if not user:
        logging.error("Unable to determine the user who issued the claim.")
        return

    # Prevent double‑claiming
    if original_claimant(issue_number):
        comment(issue_number, f"⚠️ @{user}, this bounty has already been claimed.")
        return

    # Assign the claimant and acknowledge
    assign(issue_number, user)
    comment(issue_number, f"✅ **@{user}** has claimed this bounty!")
    notify.send(f"@{user} claimed bounty #{issue_number} on {BOARD_REPO}")


if __name__ == "__main__":
    main()
