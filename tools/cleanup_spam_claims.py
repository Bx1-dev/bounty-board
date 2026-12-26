#!/usr/bin/env python3
"""Révoque les claims frauduleux d'un compte et ferme ses PR sur le board.

Contexte : laikhlas009-maker ouvrait une PR bidon sur le board (corps `/claim #N`,
`resolve #N`) pour rafler le claim avant tout dev légitime, sans jamais toucher au
dépôt source. Ce script :
  1. ferme ses PR ouvertes sur le board (commentaire explicatif) ;
  2. retire le label `claimed` des primes qu'il a réclamées, supprime ses
     commentaires de claim (pour que `original_claimant` reparte de zéro) et
     laisse un commentaire de révocation.

Usage : SUSPECT=laikhlas009-maker python tools/cleanup_spam_claims.py [--apply]
"""
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gh  # noqa: E402

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
SUSPECT = os.environ.get("SUSPECT", "laikhlas009-maker")
APPLY = "--apply" in sys.argv
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")
LINK_RX = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)")


def get(url, params=None):
    return gh.get_json(url, HEADERS, params=params)


def _send(method, url, payload):
    if not APPLY:
        print(f"  [dry] {method} {url} {str(payload)[:100]}")
        return None
    fn = {"POST": gh.post_json, "PATCH": gh.patch_json}[method]
    time.sleep(0.4)
    return fn(url, HEADERS, payload)


def _delete(url):
    if not APPLY:
        print(f"  [dry] DELETE {url}")
        return
    time.sleep(0.4)
    gh.request("DELETE", url, HEADERS)
    print("  deleted", url.rsplit("/", 1)[-1])


def close_spam_prs():
    prs = get(f"{API}/repos/{BOARD_REPO}/pulls", {"state": "open", "per_page": 100})
    closed = 0
    for pr in prs if isinstance(prs, list) else []:
        if (pr.get("user") or {}).get("login") != SUSPECT:
            continue
        body = (
            "Closing: this PR targets the board repository (the broker's infrastructure) "
            "instead of the source repository of the bounty. It contains no fix for the "
            "referenced issue, cannot be merged, and the claim it triggered is revoked. "
            "Real work must be submitted as a pull request on the source repository."
        )
        _send("POST", f"{API}/repos/{BOARD_REPO}/issues/{pr['number']}/comments", {"body": body})
        _send("PATCH", f"{API}/repos/{BOARD_REPO}/pulls/{pr['number']}", {"state": "closed"})
        print(f"PR #{pr['number']} fermée")
        closed += 1
    return closed


def revoke_claims():
    issues = get(
        f"{API}/repos/{BOARD_REPO}/issues",
        {"state": "open", "labels": "claimed", "per_page": 100},
    )
    revoked = 0
    for issue in issues if isinstance(issues, list) else []:
        number = issue["number"]
        comments = get(f"{API}/repos/{BOARD_REPO}/issues/{number}/comments", {"per_page": 100})
        claimant, claim_comment_ids = None, []
        for item in comments if isinstance(comments, list) else []:
            match = CLAIMED_RX.search(item.get("body") or "")
            if not match:
                continue
            if claimant is None:
                claimant = match.group(1)
            if match.group(1) == SUSPECT:
                claim_comment_ids.append(item["id"])
        if claimant != SUSPECT:
            continue
        link = LINK_RX.search(issue.get("body") or "")
        source = f"{link.group(1)}#{link.group(2)}" if link else "the source repository"
        for cid in claim_comment_ids:
            _delete(f"{API}/repos/{BOARD_REPO}/issues/comments/{cid}")
        labels = [label["name"] for label in issue.get("labels", []) if label["name"] != "claimed"]
        _send("PATCH", f"{API}/repos/{BOARD_REPO}/issues/{number}", {"labels": labels})
        _send(
            "POST",
            f"{API}/repos/{BOARD_REPO}/issues/{number}/comments",
            {
                "body": (
                    f"⛔ Claim by @{SUSPECT} revoked. The linked PR was opened on the board "
                    f"repository, not on the source repository ({source}), and contained no "
                    "work toward this bounty. A claim is only valid with a pull request on "
                    "the source repository that references the source issue. This bounty is "
                    "open again."
                )
            },
        )
        print(f"#{number} : claim de @{SUSPECT} révoqué ({source})")
        revoked += 1
    return revoked


def main():
    prs = close_spam_prs()
    claims = revoke_claims()
    print(f"{prs} PR fermée(s), {claims} claim(s) révoqué(s) pour @{SUSPECT}{'' if APPLY else ' [dry]'}")


if __name__ == "__main__":
    main()
