#!/usr/bin/env python3
# bounty-broker/claim.py — handles /claim on board issues (comment or PR body)

import json
import os
import re
import html
from pathlib import Path

import requests  # exposed for tests (monkeypatch claim.requests)

import gh
import notify
import payments

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "")
EVENT = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())

# Use a dedicated claim token if provided, otherwise fall back to the main token.
# This limits the scope of the token used for claim actions.
CLAIM_TOKEN = os.environ.get("CLAIM_TOKEN", "") or TOKEN
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
CLAIM_HEADERS = {**HEADERS, "Authorization": f"Bearer {CLAIM_TOKEN}"}

# Regular expressions for parsing commands
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")


def _sanitize_comment_body(body: str) -> str:
    """Sanitize user‑generated comment bodies.

    - Escape HTML to prevent script injection in GitHub rendered markdown.
    - Strip any stray control characters.
    - Limit length to a reasonable size (max 10 000 chars).
    """
    # Escape HTML entities
    safe_body = html.escape(body)
    # Remove control characters (except newline and tab)
    safe_body = re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]", "", safe_body)
    # Enforce length limit
    if len(safe_body) > 10_000:
        safe_body = safe_body[:10_000] + "..."
    return safe_body


def comment(issue_number: int, body: str) -> None:
    """Post a comment on a board issue.

    The body is sanitized before being sent to GitHub to avoid injection attacks.
    """
    safe_body = _sanitize_comment_body(body)
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        CLAIM_HEADERS,
        {"body": safe_body},
    )


def gh_get(url: str, params=None):
    return gh.get_json(url, CLAIM_HEADERS, params=params)


def assign(issue_number: int, user: str) -> None:
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees",
        CLAIM_HEADERS,
        {"assignees": [user]},
    )


def issue_comments(issue_number: int):
    return gh_get(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        params={"per_page": 100},
    )


def _extract_claim_number(text: str) -> int | None:
    """Extract a numeric issue/PR reference from a /claim command.

    Returns ``None`` if the pattern is not found or the number is invalid.
    """
    match = CLAIM_RX.search(text)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


def handle_claim(event: dict) -> None:
    """Core claim handling logic.

    This function is isolated for testability. It validates the incoming event,
    ensures the comment originates from a real GitHub user, and performs the
    claim workflow while protecting against malformed payloads.
    """
    # Basic validation of required fields
    if "comment" not in event or "issue" not in event:
        raise ValueError("Invalid GitHub event payload: missing comment or issue")

    comment_body = event["comment"].get("body", "")
    commenter = event["comment"].get("user", {}).get("login")
    if not commenter:
        raise ValueError("Comment author missing in payload")

    # Extract the target issue/PR number from the comment
    target_number = _extract_claim_number(comment_body)
    if target_number is None:
        # Not a claim command – nothing to do
        return

    # Prevent self‑claim loops (e.g., bot claiming its own issue)
    if commenter.lower() == "github-actions[bot]".lower():
        comment(event["issue"]["number"], "⚠️ Bots cannot claim bounties.")
        return

    # Verify the target issue exists and is a bounty
    target_issue = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{target_number}")
    if not target_issue.get("labels"):
        comment(event["issue"]["number"], f"❓ Issue #{target_number} not found or has no labels.")
        return

    # Assign the bounty to the claimant
    assign(target_number, commenter)
    comment(
        target_number,
        f"✅ **@{commenter}** has claimed this bounty! Please proceed with the solution and payment.",
    )


# Entry point for GitHub Actions
if __name__ == "__main__":
    try:
        handle_claim(EVENT)
    except Exception as exc:
        # Log minimal info to avoid leaking secrets
        notify.error(f"Claim handling failed: {exc}")
        raise
