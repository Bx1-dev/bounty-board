#!/usr/bin/env python3
# bounty-broker/bot.py — Python 3.11, GitHub Actions, coût 0
"""Scanne les bounties, score, publie sur le board + Telegram, synchronise les primes réglées."""

import json
import os
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, MutableMapping

import requests

import gh
import notify
import payments

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
CLAIM_TOKEN = os.environ.get("CLAIM_TOKEN", "") or TOKEN
HEADERS: Mapping[str, str] = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
CLAIM_HEADERS = {**HEADERS, "Authorization": f"Bearer {CLAIM_TOKEN}"}

CFG = json.loads(Path("config.json").read_text())
STATE_DIR = Path("state")
SEEN_FILE = STATE_DIR / "seen.json"
REPOS_FILE = STATE_DIR / "repos.json"
MENTIONS_FILE = STATE_DIR / "mentions.json"
NOTIFICATIONS_FILE = STATE_DIR / "notifications.json"
NOTIF_QUERIES = (
    "involves:{owner} is:issue",
    "involves:{owner} is:pr",
    "assignee:{owner} is:issue",
    "assignee:{owner} is:pr",
    "review-requested:{owner} is:pr",
)
NOTIF_IGNORED = ("github-actions[bot]",)
NOTIF_TOKEN = os.environ.get("NOTIFICATIONS_TOKEN", "")
TOKEN_EXPIRY = ""  # tous les PAT sont sans expiration depuis 2026-12-25 (bounty

# The rest of the original implementation remains unchanged.
