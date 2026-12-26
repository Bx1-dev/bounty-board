#!/usr/bin/env python3
"""Auto-merge des PR du board : PR du réclamant, tests verts, mergeable clean, non-draft."""

import json
import os
import re
import time
from pathlib import Path

import requests

import gh
import notify
import payments

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "")
SEEN_FILE = Path("state/seen.json")
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")
COMMISSION_RX = re.compile(r"💸\s*(?:Commission courtier|Broker fee)")
SENSITIVE_FILES = {
    "bot.py",
    "claim.py",
    "merge.py",
    "payments.py",
    "notify.py",
    "gh.py",
    "solve.py",
    "watchdog.py",
    "config.json",
    "requirements.txt",
    "requirements-dev.txt",
    "ruff.toml",
    # crochets de démarrage Python / pytest : importés automatiquement depuis la racine
    # du dépôt au prochain workflow, même sans modifier un fichier protégé.
    "sitecustomize.py",
    "usercustomize.py",
    "conftest.py",
    "pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
}
SENSITIVE_DIRS = (".github/", "tools/")
# Seules ces associations GitHub sont fusionnées automatiquement. Une PR externe (NONE,
# FIRST_TIME_CONTRIBUTOR, CONTRIBUTOR...) peut ajouter n'importe quel fichier hors liste
# noire : elle ne doit jamais entrer dans main sans revue humaine — sinon le prochain
# workflow (bounty-scan, auto-merge) exécute son code avec les secrets du dépôt.
TRUSTED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}

MERGE_MUTATION = (
    "mutation($id: ID!) { mergePullRequest(input: {pullRequestId: $id, mergeMethod: SQUASH}) "
    "{ pullRequest { merged } } }"
)


def gh_get(url, params=None):
    return gh.get_json(url, HEADERS, params=params)


def tests_green(head_sha):
    """Vrai si le dernier run « tests » du commit de la PR est un succès."""
    data = gh_get(f"{API}/repos/{BOARD_REPO}/actions/runs", {"event": "pull_request", "per_page": 100})
    runs = [r for r in data.get("workflow_runs", []) if r.get("head_sha") == head_sha and r.get("name") == "tests"]
    if not runs:
        return False
    runs.sort(key=lambda r: r.get("created_at") or "")
    return runs[-1].get("conclusion") == "success"


def trusted_author(item):
    """Seuls le bot et le propriétaire du board peuvent écrire un commentaire de claim."""
    login = ((item.get("user") or {}).get("login") or "").lower()
    return login.endswith("[bot]") or login == BOARD_REPO.split("/")[0].lower()


def claimant(issue_number):
    """Premier réclamant enregistré par le bot sur l'issue, sinon None."""
    comments = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments", {"per_page": 100})
    for item in comments:
        if not trusted_author(item):
            continue
        match = CLAIMED_RX.search(item.get("body") or "")
        if match:
            return match.group(1)
    return None


def mergeable(pr_number):
    """État de mergeabilité ; GitHub répond « unknown » juste après un merge → petite attente."""
    state = None
    for attempt in range(3):
        pr = gh_get(f"{API}/repos/{BOARD_REPO}/pulls/{pr_number}")
        state = pr.get("mergeable_state")
        if state != "unknown":
            break
        if attempt < 2:
            time.sleep(2)
    return state


def commission_entry(number):
    """Entrée state/seen.json de l'issue du board (None si inconnue)."""
    try:
        seen = json.loads(SEEN_FILE.read_text())
    except (OSError, ValueError):
        return None
    for entry in seen.values():
        if entry.get("board") == number:
            return entry
    return None


def remind_commission(number, entry):
    """Verrou de merge : demande la commission (10 %) une seule fois sur l'issue."""
    comments = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{number}/comments", {"per_page": 100})
    if any(COMMISSION_RX.search(item.get("body") or "") for item in comments):
        return
    commission = entry.get("commission") or 0
    dev = entry.get("commission_dev") or ""
    body = (
        f"💸 {payments.instructions(commission, lead='Broker fee due before merge')}\n"
        f"The merge runs automatically once the payment is confirmed. @{dev}"
    )
    gh.post_json(f"{API}/repos/{BOARD_REPO}/issues/{number}/comments", HEADERS, {"body": body})


def merge_pr(node_id):
    """Merge squash via GraphQL (l'API REST renvoie 403 « Resource not accessible by integration »)."""
    response = gh.post_json(f"{API}/graphql", HEADERS, {"query": MERGE_MUTATION, "variables": {"id": node_id}})
    data = response.json()
    if data.get("errors"):
        raise RuntimeError("; ".join(error.get("message", "") for error in data["errors"]))
    return bool(data["data"]["mergePullRequest"]["pullRequest"]["merged"])


def touches_sensitive(pr_number):
    """Vrai si la PR touche un fichier d'orchestration (workflows, bot, config, deps).

    Une PR de dev ne doit jamais pouvoir modifier le code qui tourne avec les secrets
    (bot.py, workflows, tools) ni la config qui pilote les commissions.
    """
    files = gh_get(f"{API}/repos/{BOARD_REPO}/pulls/{pr_number}/files", {"per_page": 100})
    for item in files if isinstance(files, list) else []:
        name = item.get("filename") or ""
        if name in SENSITIVE_FILES or name.startswith(SENSITIVE_DIRS):
            return True
    return False


def main():
    merged = []
    prs = gh_get(f"{API}/repos/{BOARD_REPO}/pulls", {"state": "open", "per_page": 100})
    for pr in prs:
        if pr.get("draft"):
            continue
        author = pr["user"]["login"]
        if author.endswith("[bot]"):
            continue
        if (pr.get("author_association") or "").upper() not in TRUSTED_ASSOCIATIONS:
            print(f"merge: PR #{pr['number']} externe ({pr.get('author_association')}) — merge refusé")
            continue
        body = pr.get("body") or ""
        match = CLAIM_RX.search(body) or CLOSES_RX.search(body)
        if not match:
            continue
        number = int(match.group(1))
        issue = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{number}")
        if issue.get("state") != "open":
            continue
        labels = [label["name"] for label in issue.get("labels", [])]
        if "claimed" not in labels:
            continue
        owner = claimant(number) or ((issue.get("assignee") or {}).get("login"))
        if owner and owner.lower() != author.lower():
            continue
        if mergeable(pr["number"]) != "clean":
            continue
        if not tests_green(pr["head"]["sha"]):
            continue
        if touches_sensitive(pr["number"]):
            print(f"merge: PR #{pr['number']} touche un fichier sensible — merge refusé")
            continue
        entry = commission_entry(number)
        # commission vérifiée uniquement (le /paid owner-only de bot.py est le verrou) :
        # un simple commentaire « référence » (declared) ne débloque plus le merge, et une
        # prime absente de l'état n'est jamais mergée à l'aveugle.
        if not entry or entry.get("commission_status") != "verified":
            if entry:
                remind_commission(number, entry)
            continue
        try:
            ok = merge_pr(pr["node_id"])
        except (requests.HTTPError, RuntimeError, KeyError) as exc:
            print(f"merge: PR #{pr['number']} refusée — {exc}")
            continue
        if ok:
            merged.append(pr["number"])
            notify.telegram(f"Merged: PR #{pr['number']} on #{number} (@{author}).")
            try:
                gh.patch_json(
                    f"{API}/repos/{BOARD_REPO}/issues/{number}",
                    HEADERS,
                    {"state": "closed", "state_reason": "completed"},
                )
            except requests.HTTPError as exc:
                print(f"merge: fermeture impossible de #{number} — {exc}")
            try:
                gh.post_json(
                    f"{API}/repos/{BOARD_REPO}/issues/{number}/comments",
                    HEADERS,
                    {"body": f"✅ PR #{pr['number']} merged. @{author}'s fix accepted."},
                )
            except requests.HTTPError as exc:
                print(f"merge: commentaire impossible sur #{number} — {exc}")
    print(f"{len(merged)} PR mergée(s) : {merged}")
    return merged


if __name__ == "__main__":
    try:
        main()
    except requests.HTTPError as exc:  # pragma: no cover - garde-fou CI
        print(f"merge: erreur HTTP {exc}")
        raise
