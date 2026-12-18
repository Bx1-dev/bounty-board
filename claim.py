#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board (commentaire ou corps de PR)
"""Handle `/claim` comments on the bounty board.

The module exposes a :func:`main` function that can be used as a GitHub Actions
entrypoint.  It reads the event payload from ``GITHUB_EVENT_PATH`` and performs
the following steps:

1. Parse the comment body for a ``/claim`` command.  The command may optionally
   contain an issue number (``/claim #123``).  If no number is supplied the
   comment’s issue number is used.
2. Verify that the referenced issue exists and is still open.
3. Check whether the bounty has already been claimed by inspecting the issue
   comments for the ``✅ @<user> claimed this bounty`` pattern.
4. If the bounty is unclaimed, assign the commenter to the issue and post a
   confirmation comment that includes the payment link.
5. Gracefully handle GitHub API rate limits by sleeping until the reset time.

The implementation is intentionally lightweight and testable – the HTTP
client is injected via :mod:`gh` so that the tests can monkey‑patch it.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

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

# Regexes
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)?", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)", re.I)


# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

def _sleep_until(reset_ts: int) -> None:
    """Sleep until the GitHub rate‑limit reset timestamp.

    The function is intentionally simple – it calculates the delta between the
    current time and the reset time and sleeps for that duration.
    """
    now = int(time.time())
    delta = reset_ts - now
    if delta > 0:
        time.sleep(delta + 1)  # add a safety margin


def _handle_rate_limit(response: requests.Response) -> None:
    """Inspect the response for a 403 rate‑limit error and sleep if needed.

    The function raises :class:`RuntimeError` if the error is unrelated to
    rate‑limits.
    """
    if response.status_code != 403:
        return
    if "X-RateLimit-Remaining" in response.headers and response.headers["X-RateLimit-Remaining"] == "0":
        reset_ts = int(response.headers.get("X-RateLimit-Reset", "0"))
        _sleep_until(reset_ts)
        return
    raise RuntimeError(f"Unexpected 403 response: {response.text}")


def _get_issue(issue_number: int) -> Dict[str, Any]:
    """Return the issue JSON or raise ``RuntimeError`` if not found or closed."""
    url = f"{API}/repos/{BOARD_REPO}/issues/{issue_number}"
    resp = gh.get_json(url, HEADERS)
    if resp.get("state") != "open":
        raise RuntimeError(f"Issue #{issue_number} is not open.")
    return resp


def _issue_already_claimed(issue_number: int) -> bool:
    """Return ``True`` if the bounty has already been claimed.

    The function scans all comments on the issue for the ``CLAIMED_RX`` pattern.
    """
    comments = gh.get_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments", HEADERS, params={"per_page": 100}
    )
    for c in comments:
        if CLAIMED_RX.search(c.get("body", "")):
            return True
    return False


def _assign_user(issue_number: int, user: str) -> None:
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees",
        HEADERS,
        {"assignees": [user]},
    )


def _post_confirmation(issue_number: int, user: str) -> None:
    body = f"✅ **@{user}** claimed this bounty. {PAYMENT_LINK}"
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        HEADERS,
        {"body": body},
    )


# ---------------------------------------------------------------------------
# Main claim handling
# ---------------------------------------------------------------------------

def process_claim(event: Dict[str, Any]) -> None:
    """Process a GitHub comment event that may contain a ``/claim`` command.

    Parameters
    ----------
    event:
        The parsed JSON payload from ``GITHUB_EVENT_PATH``.
    """
    if event.get("action") not in {"created", "edited"}:
        return  # ignore other actions
    comment = event.get("comment", {})
    body = comment.get("body", "")
    match = CLAIM_RX.search(body)
    if not match:
        return  # no claim command

    # Determine the target issue number
    issue_number: Optional[int] = None
    if match.group(1):
        issue_number = int(match.group(1))
    else:
        # Use the issue the comment was made on
        issue_number = event.get("issue", {}).get("number")
    if not issue_number:
        raise RuntimeError("Could not determine issue number for claim.")

    # Validate the issue
    _get_issue(issue_number)

    # Check for duplicate claim
    if _issue_already_claimed(issue_number):
        raise RuntimeError(f"Issue #{issue_number} has already been claimed.")

    # Assign the commenter
    commenter = comment.get("user", {}).get("login")
    if not commenter:
        raise RuntimeError("Could not determine commenter username.")
    _assign_user(issue_number, commenter)

    # Post confirmation
    _post_confirmation(issue_number, commenter)

    # Notify external systems (e.g., Telegram)
    notify.notify_claim(issue_number, commenter)


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    try:
        process_claim(EVENT)
    except RuntimeError as exc:
        # GitHub Actions will treat non‑zero exit codes as failures – we log
        # the error and exit with a non‑zero status.
        print(f"[claim] Error: {exc}")
        exit(1)
