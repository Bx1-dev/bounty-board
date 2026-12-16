#!/usr/bin/env python3
# bounty-broker/bot.py — Python 3.11, GitHub Actions, coût 0
"""Scanne les bounties, score, publie sur le board + Discord, synchronise les primes réglées."""

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
BOARD_REPO = os.environ["BOARD_REPO"]
DISCORD = os.environ.get("DISCORD_WEBHOOK_URL", "")
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

CFG = json.loads(Path("config.json").read_text())
STATE_DIR = Path("state")
SEEN_FILE = STATE_DIR / "seen.json"
REPOS_FILE = STATE_DIR / "repos.json"

AMOUNT_PATTERNS = [
    re.compile(r"(?:US)?\$\s?([\d,]+(?:\.\d+)?)"),
    re.compile(r"([\d,]+(?:\.\d+)?)\s?(?:USD|USDT)"),
    re.compile(r"[💎🪙]\s*([\d,]+(?:\.\d+)?)"),
    re.compile(r"([\d,]+)\s?€"),
]

PAYMENT_RX = re.compile(
    r"(paid|payment|payout|reward(ed)?|sent|transfer(red)?|\btx\b|transaction|0x[a-fA-F0-9]{8,}|✅|💰)",
    re.I,
)


def payment_evidence(comments):
    """Retourne le lien du commentaire qui atteste le paiement, sinon None."""
    for item in comments or []:
        if PAYMENT_RX.search(item.get("body") or ""):
            return item.get("html_url") or "commentaire"
    return None


def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))


def parse_amount(text):
    best = 0.0
    for rx in AMOUNT_PATTERNS:
        for match in rx.finditer(text or ""):
            try:
                best = max(best, float(match.group(1).replace(",", "")))
            except ValueError:
                pass
    return best


def gh_get(url, params=None):
    response = requests.get(url, headers=HEADERS, params=params, timeout=30)
    response.raise_for_status()
    return response.json()


def search_bounties():
    issues = []
    for query in CFG["queries"]:
        data = gh_get(f"{API}/search/issues", {"q": query, "sort": "created", "order": "desc", "per_page": 50})
        issues.extend(data.get("items", []))
        time.sleep(2)  # limite search : 30 requêtes/min
    return issues


def repo_language(full_name, cache):
    if full_name in cache:
        return cache[full_name]
    try:
        language = gh_get(f"{API}/repos/{full_name}").get("language") or "unknown"
    except requests.HTTPError:
        language = "unknown"
    cache[full_name] = language
    return language


def score(amount, comments, created_at):
    created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    age_hours = max(1.0, (datetime.now(timezone.utc) - created).total_seconds() / 3600)
    freshness = 1.0 + max(0.0, (48 - age_hours) / 48)
    return round(amount / (1 + comments) * freshness, 1)


def create_board_issue(issue, amount, language, sc):
    full_name = issue["repository_url"].split("/repos/")[-1]
    title = f"[BOUNTY ${amount:g}] {full_name}#{issue['number']} — {issue['title'][:80]}"
    body = (
        f"**Prime :** ${amount:g}\n"
        f"**Langage :** {language}\n"
        f"**Score :** {sc}\n"
        f"**Lien :** {issue['html_url']}\n\n"
        f"---\n"
        f"Réclamer : commente `/claim` sur cette issue.\n"
        f"Commission courtier : {int(CFG['commission_rate'] * 100)} %."
    )
    response = requests.post(
        f"{API}/repos/{BOARD_REPO}/issues",
        headers=HEADERS,
        json={"title": title, "body": body, "labels": ["bounty", f"lang:{language.lower()}", "open"]},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["number"]


def discord_post(issue, amount, language, sc, board_number):
    if not DISCORD:
        return
    content = (
        f"💎 **${amount:g}** · `{language}` · score **{sc}**\n"
        f"**{issue['title'][:100]}**\n"
        f"{issue['html_url']}\n"
        f"Réclamer → {CFG['board_url']}/issues/{board_number}"
    )
    requests.post(DISCORD, json={"content": content}, timeout=30)


def notify_pending(seen):
    """Poste sur Discord les primes déjà publiées sur le board mais pas encore annoncées."""
    if not DISCORD:
        return 0
    posted = 0
    for entry in seen.values():
        if entry.get("notified") or entry.get("solved") or not entry.get("board"):
            continue
        url = entry.get("url") or ""
        try:
            issue = gh_get(url.replace("https://github.com/", f"{API}/repos/"))
        except requests.HTTPError:
            continue
        discord_post(
            issue,
            float(entry.get("amount", 0.0)),
            entry.get("lang", "unknown"),
            entry.get("score", 0),
            entry["board"],
        )
        entry["notified"] = True
        posted += 1
        time.sleep(1)
    return posted


def ensure_labels():
    """Répare les labels manquants sur les issues du board (ex. création via token restreint)."""
    issues = gh_get(f"{API}/repos/{BOARD_REPO}/issues", {"state": "open", "per_page": 100})
    fixed = 0
    for issue in issues:
        if issue.get("pull_request"):
            continue
        title = issue.get("title") or ""
        if not title.startswith("[BOUNTY"):
            continue
        names = {label["name"] for label in issue.get("labels", [])}
        wanted = []
        if "bounty" not in names:
            wanted.append("bounty")
        if "open" not in names:
            wanted.append("open")
        match = re.search(r"Langage\s*:\s*\**\s*([A-Za-z+#]+)", issue.get("body") or "")
        if match:
            lang_label = f"lang:{match.group(1).lower()}"
            if lang_label not in names:
                wanted.append(lang_label)
        if wanted:
            response = requests.post(
                f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/labels",
                headers=HEADERS,
                json={"labels": wanted},
                timeout=30,
            )
            if response.ok:
                fixed += 1
    return fixed


def sync_claimed(seen):
    """Ferme les issues du board dont l'issue d'origine est fermée (prime réglée)."""
    board_issues = gh_get(f"{API}/repos/{BOARD_REPO}/issues", {"labels": "claimed", "state": "open", "per_page": 50})
    rate = float(CFG.get("commission_rate", 0.10))
    solved = 0
    for board_issue in board_issues:
        match = re.search(r"https://github\.com/[^\s]+/issues/\d+", board_issue.get("body") or "")
        if not match:
            continue
        try:
            original = gh_get(match.group(0).replace("https://github.com/", f"{API}/repos/"))
        except requests.HTTPError:
            continue
        if original.get("state") != "closed":
            continue
        path = match.group(0).split("github.com/", 1)[-1].split("/")
        repo = "/".join(path[:2])
        number = path[-1]
        try:
            comments = gh_get(f"{API}/repos/{repo}/issues/{number}/comments", {"per_page": 100})
        except requests.HTTPError:
            comments = []
        evidence = payment_evidence(comments)
        amount = 0.0
        for entry in seen.values():
            if entry.get("board") == board_issue["number"]:
                amount = float(entry.get("amount", 0.0))
                entry["solved"] = True
                entry["paid"] = bool(evidence)
                entry["paid_evidence"] = evidence
                entry["commission"] = round(amount * rate, 2)
                entry["solved_at"] = datetime.now(timezone.utc).isoformat()
                break
        commission = round(amount * rate, 2)
        if evidence:
            body = f"✅ Prime réglée — paiement confirmé ({evidence}) — commission due : ${commission:g}. Merci !"
        else:
            body = (
                f"⚠️ Issue source fermée — preuve de paiement non détectée. "
                f"Commission due : ${commission:g} (à confirmer)."
            )
        requests.post(
            f"{API}/repos/{BOARD_REPO}/issues/{board_issue['number']}/comments",
            headers=HEADERS,
            json={"body": body},
            timeout=30,
        )
        requests.post(
            f"{API}/repos/{BOARD_REPO}/issues/{board_issue['number']}/labels",
            headers=HEADERS,
            json={"labels": ["solved"]},
            timeout=30,
        )
        requests.patch(
            f"{API}/repos/{BOARD_REPO}/issues/{board_issue['number']}",
            headers=HEADERS,
            json={"state": "closed"},
            timeout=30,
        )
        solved += 1
    return solved


def main():
    seen = load(SEEN_FILE, {})
    repos = load(REPOS_FILE, {})
    min_amount = CFG["min_amount"]
    niche = {language.lower() for language in CFG.get("languages", [])}
    created = 0

    seen_urls = {entry.get("url") for entry in seen.values()}
    for issue in search_bounties():
        key = str(issue["id"])
        if key in seen or issue.get("pull_request"):
            continue
        full_name = issue["repository_url"].split("/repos/")[-1]
        # Ne jamais republier les issues du board lui-même (label bounty → boucle infinie)
        if full_name.lower() == BOARD_REPO.lower() or issue["html_url"] in seen_urls or "[BOUNTY" in issue.get("title", ""):
            continue
        labels_text = " ".join(label["name"] for label in issue.get("labels", []))
        text = f"{issue['title']}\n{issue.get('body') or ''}\n{labels_text}"
        amount = parse_amount(text)
        if amount < min_amount:
            continue
        language = repo_language(full_name, repos)
        if niche and language.lower() not in niche:
            continue
        sc = score(amount, issue.get("comments", 0), issue["created_at"])
        board_number = create_board_issue(issue, amount, language, sc)
        discord_post(issue, amount, language, sc, board_number)
        seen[key] = {
            "board": board_number,
            "amount": amount,
            "lang": language,
            "score": sc,
            "url": issue["html_url"],
            "at": datetime.now(timezone.utc).isoformat(),
            "notified": bool(DISCORD),
        }
        created += 1
        time.sleep(1)

    labels_fixed = ensure_labels()
    solved = sync_claimed(seen)
    notified = notify_pending(seen)
    save(SEEN_FILE, seen)
    save(REPOS_FILE, repos)
    print(
        f"{created} nouvelle(s) bounty(ies) publiée(s), {labels_fixed} label(s) réparé(s), "
        f"{solved} réglée(s), {notified} annoncée(s) sur Discord, {len(seen)} au total"
    )


if __name__ == "__main__":
    main()
