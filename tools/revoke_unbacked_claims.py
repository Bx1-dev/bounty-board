#!/usr/bin/env python3
"""Révoque les claims du board sans PR réelle sur le dépôt source.

Règle : un claim n'est valide que si le réclamant a une pull request sur le dépôt
source qui référence l'issue source. Les claims hérités de l'ancien modèle (PR sur
le board, simple commentaire) sont révoqués : commentaire de claim supprimé, label
`claimed` retiré, commentaire explicatif posé.

Usage : python tools/revoke_unbacked_claims.py [--apply]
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


def trusted(item):
    login = ((item.get("user") or {}).get("login") or "").lower()
    return login.endswith("[bot]") or login == BOARD_REPO.split("/")[0].lower()


def _delete(url):
    if not APPLY:
        print(f"  [dry] DELETE {url}")
        return
    time.sleep(0.4)
    gh.request("DELETE", url, HEADERS)


def _post(url, payload):
    if not APPLY:
        print(f"  [dry] POST {url} {str(payload)[:90]}")
        return
    time.sleep(0.4)
    gh.post_json(url, HEADERS, payload)


def _patch(url, payload):
    if not APPLY:
        print(f"  [dry] PATCH {url} {payload}")
        return
    time.sleep(0.4)
    gh.patch_json(url, HEADERS, payload)


def source_pr(login, repo, number):
    data = get(f"{API}/search/issues", {"q": f"repo:{repo} is:pr author:{login}", "per_page": 100})
    for pr in data.get("items", []) if isinstance(data, dict) else []:
        text = f"{pr.get('title') or ''}\n{pr.get('body') or ''}"
        if re.search(rf"(?<![\w/])#{number}\b", text):
            return pr.get("html_url")
    return None


def main():
    issues = get(f"{API}/repos/{BOARD_REPO}/issues", {"state": "open", "labels": "claimed", "per_page": 100})
    revoked = kept = 0
    for issue in issues if isinstance(issues, list) else []:
        number = issue["number"]
        comments = get(f"{API}/repos/{BOARD_REPO}/issues/{number}/comments", {"per_page": 100})
        claimant, claim_ids = None, []
        for item in comments if isinstance(comments, list) else []:
            match = CLAIMED_RX.search(item.get("body") or "")
            if match and trusted(item):
                claimant = claimant or match.group(1)
                claim_ids.append(item["id"])
        if not claimant:
            continue
        link = LINK_RX.search(issue.get("body") or "")
        if not link:
            continue
        repo, src_num = link.group(1), int(link.group(2))
        if source_pr(claimant, repo, src_num):
            kept += 1
            continue
        print(f"#{number} : claim @{claimant} sans PR sur {repo}#{src_num} -> révocation")
        for cid in claim_ids:
            _delete(f"{API}/repos/{BOARD_REPO}/issues/comments/{cid}")
        labels = [lbl["name"] for lbl in issue.get("labels", []) if lbl["name"] != "claimed"]
        _patch(f"{API}/repos/{BOARD_REPO}/issues/{number}", {"labels": labels})
        _post(
            f"{API}/repos/{BOARD_REPO}/issues/{number}/comments",
            {
                "body": (
                    f"⛔ Claim by @{claimant} revoked: no pull request by @{claimant} on "
                    f"`{repo}` references {repo}#{src_num}. A claim requires an open pull "
                    "request on the source repository. This bounty is open again."
                )
            },
        )
        revoked += 1
    print(f"{revoked} claim(s) révoqué(s), {kept} conservé(s){'' if APPLY else ' [dry]'}")


if __name__ == "__main__":
    main()
