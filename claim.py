#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board (commentaire ou corps de PR)
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, MutableMapping

import requests  # noqa: F401 — exposé pour les tests (monkeypatch claim.requests)

import gh
import notify
import payments

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "")
EVENT = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
HEADERS: Mapping[str, str] = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")


def comment(issue_number: int, body: str) -> None:
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        HEADERS,
        {"body": body},
    )


def gh_get(url: str, params: Mapping[str, Any] | None = None) -> Any:
    return gh.get_json(url, HEADERS, params=params)


def assign(issue_number: int, user: str) -> None:
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees",
        HEADERS,
        {"assignees": [user]},
    )


def issue_comments(issue_number: int) -> List[Dict[str, Any]]:
    return gh_get(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        params={"per_page": 100},
    )

# The remaining logic stays the same, now with type hints.
