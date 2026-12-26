#!/usr/bin/env python3
# bounty-broker/claim.py — gère /claim sur les issues du board (commentaire ou corps de PR)
import json
import os
import re
from pathlib import Path

import requests  # noqa: F401 — exposé pour les tests (monkeypatch claim.requests)

import gh
import notify
import payments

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
CLAIM_RX = re.compile(r"/claim\s+#?(\d+)", re.I)
CLOSES_RX = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")
SOURCE_RX = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)")


def comment(issue_number, body):
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments",
        HEADERS,
        {"body": body},
    )


def gh_get(url, params=None):
    return gh.get_json(url, HEADERS, params=params)


def assign(issue_number, user):
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/assignees",
        HEADERS,
        {"assignees": [user]},
    )


def issue_comments(issue_number):
    return gh_get(f"{API}/repos/{BOARD_REPO}/issues/{issue_number}/comments", params={"per_page": 100})


def trusted_author(item):
    """Vrai si le commentaire vient du bot ou du propriétaire du board.

    Un tiers ne doit pas pouvoir forger un faux « ✅ @x claimed this bounty » en commentaire :
    ce texte est la source de vérité du premier réclamant (claim, merge, commissions).
    """
    login = ((item.get("user") or {}).get("login") or "").lower()
    return login.endswith("[bot]") or login == BOARD_REPO.split("/")[0].lower()


def original_claimant(issue_number):
    """Premier réclamant enregistré par le bot sur l'issue, sinon None."""
    for item in issue_comments(issue_number):
        if not trusted_author(item):
            continue
        match = CLAIMED_RX.search(item.get("body") or "")
        if match:
            return match.group(1)
    return None


def has_comment(issue_number, *needles):
    comments = issue_comments(issue_number)
    return any(needle in (item.get("body") or "") for item in comments for needle in needles)


def source_issue(issue):
    """(dépôt, numéro) de la prime source déclarée dans le corps de l'issue du board."""
    match = SOURCE_RX.search(issue.get("body") or "")
    return (match.group(1), int(match.group(2))) if match else None


def source_pr_for(login, issue):
    """URL de la PR de `login` sur le dépôt source qui référence l'issue source, sinon None.

    Une prime du board est un miroir : le travail se livre sur le dépôt source, jamais sur
    le board (une PR ouverte sur le board ne touche pas au projet et ne résout rien).

    On liste les PR ouvertes du dépôt source (REST) au lieu de passer par /search/issues :
    avec le GITHUB_TOKEN des Actions, la recherche `author:` renvoie 0 résultat.
    """
    ref = source_issue(issue)
    if not ref:
        return None
    repo, number = ref
    try:
        prs = gh_get(
            f"{API}/repos/{repo}/pulls",
            {"state": "open", "per_page": 100, "sort": "created", "direction": "desc"},
        )
    except requests.HTTPError:
        return None
    for pr in prs if isinstance(prs, list) else []:
        author = ((pr.get("user") or {}).get("login") or "").lower()
        if author != login.lower():
            continue
        text = f"{pr.get('title') or ''}\n{pr.get('body') or ''}"
        if re.search(rf"(?<![\w/])#{number}\b", text):
            return pr.get("html_url")
    return None


def claim_issue(issue, user, source=""):
    """Assigne la prime à `user`, pose le label claimed et réclame la commission."""
    labels = [label["name"] for label in issue.get("labels", [])]
    if "bounty" not in labels:
        return
    # Prime fermée ou écartée au tri : aucune réclamation (le sweep /claim du 24/12 a assigné
    # 11 issues fermées d'un coup, dont des primes déjà annulées → commissions fantômes).
    if issue.get("state", "open") != "open" or "wontfix" in labels:
        return
    assignee = (issue.get("assignee") or {}).get("login")
    if "claimed" in labels:
        owner = original_claimant(issue["number"]) or assignee
        if owner and owner.lower() == user.lower():
            if not assignee:
                assign(issue["number"], user)  # répare l'assignation manquante
            return  # idempotent : déjà réclamée par ce dev
        if not owner:
            # label claimed sans assigné ni historique → on assigne le réclamant
            assign(issue["number"], user)
            return
        if not assignee:
            assign(issue["number"], owner)
        comment(issue["number"], f"Already claimed by @{owner}.")
        return

    ref = source_issue(issue)
    if ref:
        repo, number = ref
        pr_url = source_pr_for(user, issue)
        if not pr_url:
            # Anti-squat : sans PR réelle sur le dépôt source, un /claim ne réserve rien.
            # (laikhlas009-maker & co ouvraient une PR bidon sur le board pour rafler la prime)
            comment(
                issue["number"],
                f"⛔ @{user} — claim refused: no open pull request by @{user} on `{repo}` "
                f"references {repo}#{number}. Open your PR on the source repository first, "
                "then comment `/claim` again.",
            )
            return
        source = source or f"PR {pr_url}"

    assign(issue["number"], user)
    gh.post_json(
        f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/labels",
        HEADERS,
        {"labels": ["claimed"]},
    )

    owner_login = BOARD_REPO.split("/")[0].lower()
    if user.lower() == owner_login:
        # Claim du propriétaire du board : pas de commission à se facturer à soi-même.
        pr_link = source[3:] if source.startswith("PR ") else source
        comment(
            issue["number"],
            f"✅ **@{user}** claimed this bounty (owner claim, no broker fee)."
            + (f" Source PR: {pr_link}." if source else ""),
        )
        notify.telegram(f"Claim #{issue['number']}: @{user} took the bounty (owner claim).")
        return

    cfg = payments.load_config()
    rate = float(cfg.get("commission_rate", 0.10))
    match = re.search(r"\$([\d.]+)", issue["title"])
    amount = float(match.group(1)) if match else 0.0
    commission = round(amount * rate, 2)
    message = (
        f"✅ **@{user}** claimed this bounty" + (f" ({source})" if source else "") + ".\n"
        + payments.instructions(commission, cfg, lead=f"Broker fee ({int(rate * 100)}%)")
        + "\nThe bounty is yours once the PR is merged."
    )
    comment(issue["number"], message)
    notify.telegram(f"Claim #{issue['number']}: @{user} took the ${amount:g} bounty (fee ${commission:g}).")


def reconcile_assignees():
    """Répare les assignations : une prime claimed doit être assignée à son premier réclamant."""
    issues = gh_get(f"{API}/repos/{BOARD_REPO}/issues", params={"state": "open", "per_page": 100})
    for issue in issues:
        if issue.get("pull_request"):
            continue
        labels = [label["name"] for label in issue.get("labels", [])]
        if "bounty" not in labels or "claimed" not in labels:
            continue
        owner = original_claimant(issue["number"])
        if not owner:
            continue
        assignee = (issue.get("assignee") or {}).get("login")
        if assignee and assignee.lower() == owner.lower():
            continue
        assign(issue["number"], owner)
        updated = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}")
        new_assignee = (updated.get("assignee") or {}).get("login")
        if new_assignee and new_assignee.lower() == owner.lower():
            if assignee and not has_comment(issue["number"], "Assignee fixed"):
                comment(issue["number"], f"Assignee fixed: @{owner} (first claimant).")
        elif not has_comment(
            issue["number"], "cannot be assigned yet", "n'est pas encore assignable"
        ):
            comment(
                issue["number"],
                f"@{owner} claimed this bounty first but cannot be assigned yet (invite pending). "
                "The assignee will be fixed once they accept the invite or comment on the issue.",
            )


def reconcile():
    """Rattrape les assignations manquantes (idempotent).

    Les PR ouvertes sur le board ne déclenchent plus de claim : une PR sur ce dépôt touche
    le code du courtier, pas le projet de la prime (cf. `source_pr_for`).
    """
    reconcile_assignees()


def main():
    if "comment" in EVENT:
        body = (EVENT["comment"].get("body") or "").strip()
        if not body.lower().startswith("/claim"):
            return
        user = EVENT["comment"]["user"]["login"]
        issue = EVENT["issue"]
        if issue.get("pull_request"):
            # commentaire posté sur une PR du board : jamais un claim (PR = code du courtier)
            return
        claim_issue(issue, user)
        return

    if "pull_request" in EVENT:
        # PR sur le board (corps « /claim #N ») : ignorée — le travail se fait sur le dépôt source.
        return

    reconcile()


if __name__ == "__main__":
    main()
