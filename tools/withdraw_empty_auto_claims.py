#!/usr/bin/env python3
"""Retire les commentaires « Claiming this bounty… » postés par auto_claim sans PR derrière.

Règle : un claim n'est valide que si une PR ouverte de Bx1-dev sur le dépôt source
référence l'issue. Les auto-claims restés sans PR (bug du seuil avant d196f5a) sont
retirés par un commentaire court et marqués `claim_withdrawn_at` dans state/seen.json.

Usage : python tools/withdraw_empty_auto_claims.py [--apply]

Le même module est importé par bot.py (file state/withdraw_pending.json) car seul le
token CLAIM_TOKEN des Actions peut commenter sur un dépôt tiers.
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gh  # noqa: E402

API = "https://api.github.com"
ME = "Bx1-dev"
SEEN_FILE = ROOT / "state" / "seen.json"
APPLY = "--apply" in sys.argv
CLAIM_PREFIX = "Claiming this bounty. Working on a fix"
WITHDRAW_BODY = "Withdrawing my claim. I won't open a PR for this one."


def token():
    tok = os.environ.get("CLAIM_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if tok:
        return tok
    sys.path.insert(0, str(ROOT / "work"))
    from gh_token import github_token

    return github_token()


def headers(tok=None):
    return {
        "Authorization": f"Bearer {tok or token()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def has_open_pr(repo, number, hdrs):
    data = gh.get_json(
        f"{API}/search/issues",
        hdrs,
        params={"q": f"repo:{repo} is:pr is:open author:{ME}", "per_page": 100},
    )
    for pr in data.get("items", []) if isinstance(data, dict) else []:
        text = f"{pr.get('title') or ''}\n{pr.get('body') or ''}"
        if f"#{number}" in text:
            return pr.get("html_url")
    return None


def withdraw_entry(entry, hdrs):
    """Retire le claim vide d'une entrée seen. Retourne True si réglé, False si à réessayer."""
    url = entry.get("url") or ""
    if not url.startswith("https://github.com/"):
        return True
    repo, number = url[len("https://github.com/") :].split("/issues/")
    number = int(number)
    if has_open_pr(repo, number, hdrs):
        return True  # une PR existe : le claim reste valable
    comments = gh.get_json(f"{API}/repos/{repo}/issues/{number}/comments", hdrs, params={"per_page": 100})
    mine = [c for c in comments if (c.get("user") or {}).get("login") == ME]
    if not any((c.get("body") or "").startswith(CLAIM_PREFIX) for c in mine):
        return True  # rien à retirer (commentaire absent ou supprimé)
    if not any(WITHDRAW_BODY in (c.get("body") or "") for c in mine):
        try:
            gh.post_json(f"{API}/repos/{repo}/issues/{number}/comments", hdrs, {"body": WITHDRAW_BODY})
        except Exception as exc:  # réseau / 403 : on réessaiera au prochain passage
            print(f"{repo}#{number}: échec du retrait ({exc})")
            return False
    entry["claim_withdrawn_at"] = datetime.now(timezone.utc).isoformat()
    print(f"{repo}#{number}: claim vide retiré")
    return True


def main():
    hdrs = headers()
    seen = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
    withdrawn = kept = 0
    for entry in seen.values():
        if not isinstance(entry, dict) or not entry.get("auto_claimed") or entry.get("claim_withdrawn_at"):
            continue
        if not APPLY:
            print(f"{entry.get('url')}: retrait (dry)")
            withdrawn += 1
            continue
        time.sleep(0.5)
        if withdraw_entry(entry, hdrs):
            withdrawn += 1
        else:
            kept += 1
    if APPLY and withdrawn:
        SEEN_FILE.write_text(json.dumps(seen, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{withdrawn} claim(s) retiré(s), {kept} à réessayer{'' if APPLY else ' [dry]'}")


if __name__ == "__main__":
    main()
