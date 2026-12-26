#!/usr/bin/env python3
# bounty-broker/bot.py — Python 3.11, GitHub Actions, coût 0
"""Scanne les bounties, score, publie sur le board + Telegram, synchronise les primes réglées."""

import json
import os
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path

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
HEADERS = {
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
TOKEN_EXPIRY = "2027-01-25"  # PAT fine-grained local « agent-bounty-board » (push git), exp. 25/01/2027 03:51 UTC
#  → laisser vide : l'alerte d'expiration dormante ne se déclenche que si une date est posée
TOKEN_WARN_DAYS = 7
EXPIRY_FILE = STATE_DIR / "token_expiry.json"
WITHDRAW_FILE = STATE_DIR / "withdraw_pending.json"
MAX_INBOX_ALERTS = 10  # plafond de messages Telegram par passage sur la boîte de notifications

AMOUNT_PATTERNS = [
    (re.compile(r"(?:US)?\$\s?([\d,]+(?:\.\d+)?)\s?k\b", re.I), 1000),
    (re.compile(r"(?:US)?\$\s?([\d,]+(?:\.\d+)?)"), 1),
    # frontière de mot obligatoire : jamais un entier collé à un token (hexa 0xabc12345) ; USDC = USD
    (re.compile(r"(?<![0-9A-Za-z])([\d,]+(?:\.\d+)?)[ \t]?(?:USDT|USDC|USD)\b"), 1),
    (re.compile(r"💎\s*([\d,]+)"), 1),
    (re.compile(r"([\d,]+)\s?€"), 1),
]
MAX_AGE_DAYS = int(CFG.get("max_age_days", 45))

PAYMENT_RX = re.compile(
    r"(paid|payment|payout|reward(ed)?|sent|transfer(red)?|\btx\b|transaction|0x[a-fA-F0-9]{8,}|✅|💰)",
    re.I,
)
CLAIMED_RX = re.compile(r"✅\s*\*\*@([\w-]+)\*\*\s+(?:a réclamé cette prime|claimed this bounty)")
REMIND_AFTER_HOURS = 6
REMIND_EVERY_HOURS = 48


TRUSTED_ASSOC = {"CONTRIBUTOR", "COLLABORATOR", "MEMBER", "OWNER"}


def payment_evidence(comments):
    """Retourne le lien du commentaire qui atteste le paiement, sinon None.

    Seul un contributeur établi fait foi : la prose d'un inconnu qui parle de « payout »
    n'est pas une preuve (faux positif tt-metal#69121 → board #36, commentaire d'un NONE).
    """
    for item in comments or []:
        assoc = item.get("author_association")
        if assoc is not None and assoc not in TRUSTED_ASSOC:
            continue
        if PAYMENT_RX.search(item.get("body") or ""):
            return item.get("html_url") or "commentaire"
    return None


def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))


# au-delà : chiffre aberrant (log, chain id, hash) — paraspell#2915 (7.47e51), #2876 (11155111)
MAX_PLAUSIBLE_AMOUNT = 1_000_000


def parse_amount(text):
    best = 0.0
    for rx, mult in AMOUNT_PATTERNS:
        for match in rx.finditer(text or ""):
            try:
                value = float(match.group(1).replace(",", "")) * mult
            except ValueError:
                continue
            if 0 < value <= MAX_PLAUSIBLE_AMOUNT:
                best = max(best, value)
    return best


def is_fresh(issue, now=None):
    """Prime encore ouverte et récente : évite les miroirs périmés (issue source déjà fermée)."""
    if issue.get("state", "open") != "open":
        return False
    try:
        created = datetime.fromisoformat(issue["created_at"].replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return True
    now = now or datetime.now(timezone.utc)
    return (now - created).days <= MAX_AGE_DAYS


CLAIM_TEMPLATE_RX = re.compile(r"comment\s+`?/claim`?\s+on this issue to claim it", re.I)
LISTING_TITLE_RX = re.compile(r"^\[BOUNTY\s+\$[\d.,]+k?\]\s+\S+/\S+#\d+", re.I)
DIGEST_TITLE_RX = re.compile(r"bounty\s+(alert|digest|scan|report)|new\s+opportunit|bounties\s+found", re.I)
ISSUE_LINK_RX = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/issues/\d+")
DIGEST_LABELS = {"bounty-alert", "bounty-digest", "bounty-scan"}

FRAUD_RX = re.compile(
    r"(delivery team|no ?kyc|address shared privately|shared privately after confirmation|"
    r"proposal first — no pr|fixed paid after merge|"
    r"bounty[\s\]]*proposal|bounty submission|(?:us)?\$\s?\d+\s*(?:pilot\s+)?proposal|"
    r"赏金提案|懸賞提案|悬赏提案|提议金额|私下提供|"
    r"submitted under[^\n]{0,80}\btrack\b|if it qualifies|will not open a pr until|"
    r"if the team accepts|no identity check|(?:i'?d|i would) ask for|confirm the amount|"
    r"proposal for a new[^.\n]{0,80}\bbounty|not starting work until|until maintainers approve|"
    r"\[bounty claim\][^\n]{0,80}proposal|"
    r"^proposal:[^\n]{0,200}\bbounty\b[^\n]*\$\s?\d|"
    r"i'?d like to propose[^\n]{0,160}\b(?:community )?bounty\b|"
    r"before i start,?[^\n]{0,80}\bconfirm|fixed amount[^\n]{0,30}approved\?|"
    r"confirmaci[oó]n previa|me confirmes|confirmarme|sigue vigente|antes de empezar)",
    re.I,
)


def is_fraud(issue):
    """Filtre anti-arnaque : proposals de « delivery teams », paiement no-KYC/privé, gabarits suspects."""
    text = f"{issue.get('title') or ''}\n{issue.get('body') or ''}"
    for pattern in CFG.get("fraud_patterns", []):
        try:
            if re.search(pattern, text, re.I):
                return True
        except re.error:
            continue
    return bool(FRAUD_RX.search(text))


def is_mirror(issue):
    """Issue qui pointe vers notre board, recopie un gabarit ou liste plusieurs primes (digest)."""
    body = issue.get("body") or ""
    title = issue.get("title") or ""
    labels = {label["name"].lower() for label in issue.get("labels", [])}
    return (
        BOARD_REPO.lower() in body.lower()
        or bool(CLAIM_TEMPLATE_RX.search(body))
        or bool(LISTING_TITLE_RX.match(title))
        or bool(DIGEST_TITLE_RX.search(title))
        or bool(labels & DIGEST_LABELS)
        or len(ISSUE_LINK_RX.findall(body)) >= 4
    )


QUESTION_TITLE_RX = re.compile(r"^\s*(?:\[)?(?:question|help|how\s+to|how\s+do\s+i|is\s+it\s+possible)\b", re.I)
CLAIM_TITLE_RX = re.compile(r"^\s*(?:\[)?claim(?:ing)?\b(?:\s*[:\-–—\]]|\s+[—–-])", re.I)


def is_question(issue):
    """Question posée sur une prime (« Question: … ») : ce n'est pas l'annonce d'une prime."""
    return bool(QUESTION_TITLE_RX.search(issue.get("title") or ""))


def is_claim_request(issue):
    """Message d'un tiers qui demande à prendre une prime (« Claim: … ») : pas une annonce de prime."""
    return bool(CLAIM_TITLE_RX.search(issue.get("title") or ""))


def gh_get(url, params=None):
    return gh.get_json(url, HEADERS, params=params)


def gh_post(url, payload):
    return gh.post_json(url, HEADERS, payload)


def gh_patch(url, payload):
    return gh.patch_json(url, HEADERS, payload)


def gh_delete(url):
    """DELETE tolérant : un 404 (label déjà retiré) n'est pas une erreur."""
    response = requests.delete(url, headers=HEADERS, timeout=30)
    if response.status_code != 404:
        response.raise_for_status()
    return response


def gh_unassign(url, login):
    """Retire un assigné (pas d'endpoint /assignees/{login} : body JSON obligatoire)."""
    response = requests.delete(url, headers=HEADERS, json={"assignees": [login]}, timeout=30)
    if response.status_code != 404:
        response.raise_for_status()
    return response


def search_bounties():
    issues = []
    for query in CFG["queries"]:
        data = gh_get(f"{API}/search/issues", {"q": query, "sort": "created", "order": "desc", "per_page": 100})
        issues.extend(data.get("items", []))
        time.sleep(2)  # limite search : 30 requêtes/min
    return issues


def merged_pr_count(full_name):
    """Nombre de PR mergées du dépôt (1 appel search, per_page=1) ; None si l'API échoue.

    0 = dépôt qui n'a jamais rien mergé → ferme à primes (bounty farm).
    """
    try:
        data = gh_get(
            f"{API}/search/issues",
            {"q": f"repo:{full_name} is:pr is:merged", "per_page": 1},
        )
        if not isinstance(data, dict):
            return None
        return int(data.get("total_count", 0))
    except (requests.HTTPError, ValueError, TypeError, KeyError):
        return None


def repo_info(full_name, cache):
    """Langage + méta (étoiles, dernière activité, PR mergées) du dépôt, mis en cache dans repos.json."""
    cached = cache.get(full_name)
    if isinstance(cached, dict):
        if "merged_prs" not in cached:
            cached = {**cached, "merged_prs": merged_pr_count(full_name)}
            cache[full_name] = cached
        return cached
    lang = cached if isinstance(cached, str) else None
    info = {"lang": lang or "unknown", "stars": 0, "pushed_at": None, "merged_prs": None}
    try:
        data = gh_get(f"{API}/repos/{full_name}")
        info = {
            "lang": lang or data.get("language") or "unknown",
            "stars": int(data.get("stargazers_count") or 0),
            "pushed_at": data.get("pushed_at"),
            "merged_prs": merged_pr_count(full_name),
        }
    except requests.HTTPError:
        pass
    cache[full_name] = info
    return info


def trust_factor(info):
    """Multiplicateur de fiabilité : dépôt populaire et actif = mieux, dépôt abandonné = moins,
    dépôt sans aucune PR mergée (ferme à primes) = score divisé par deux."""
    factor = 1.0
    if int(info.get("stars") or 0) >= 100:
        factor += 0.1
    pushed = _parse_dt(info.get("pushed_at"))
    if pushed:
        age_days = (datetime.now(timezone.utc) - pushed).days
        if age_days <= 30:
            factor += 0.1
        elif age_days > 180:
            factor -= 0.2
    if info.get("merged_prs") == 0:
        factor *= 0.5
    return round(max(0.5, min(1.3, factor)), 2)


def score(amount, comments, created_at):
    created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    age_hours = max(1.0, (datetime.now(timezone.utc) - created).total_seconds() / 3600)
    freshness = 1.0 + max(0.0, (48 - age_hours) / 48)
    return round(amount / (1 + comments) * freshness, 1)


def auto_claim(issue, amount):
    """Réclame la prime sur l'issue source dès sa détection (commentaire via CLAIM_TOKEN)."""
    if not CFG.get("auto_claim", False):
        return False
    if is_fraud(issue):
        return False
    if amount < float(CFG.get("auto_claim_min_amount", 0)):
        return False
    full_name = issue["repository_url"].split("/repos/")[-1]
    repos = {repo.lower() for repo in CFG.get("auto_claim_repos", [])}
    if full_name.lower() not in repos:
        return False
    if issue.get("assignee"):
        return False
    labels = {label["name"].lower() for label in issue.get("labels", [])}
    if labels & {"claimed", "in progress", "assigned"}:
        return False
    body = "Claiming this bounty. Working on a fix and will open a pull request that references this issue."
    try:
        gh.post_json(
            f"{API}/repos/{full_name}/issues/{issue['number']}/comments",
            CLAIM_HEADERS,
            {"body": body},
        )
    except requests.HTTPError:
        return False
    return True


def board_live_urls():
    """URLs sources déjà présentes sur le board ouvert → n° d’issue (anti-course entre deux scans)."""
    try:
        issues = gh_get(f"{API}/repos/{BOARD_REPO}/issues", {"state": "open", "per_page": 100})
    except requests.HTTPError:
        return {}
    if not isinstance(issues, list):
        return {}
    live = {}
    for issue in issues:
        if issue.get("pull_request") or not (issue.get("title") or "").startswith("[BOUNTY"):
            continue
        match = re.search(r"https://github\.com/[^\s]+/issues/\d+", issue.get("body") or "")
        if match:
            live.setdefault(match.group(0), issue["number"])
    return live


def create_board_issue(issue, amount, language, sc):
    full_name = issue["repository_url"].split("/repos/")[-1]
    title = f"[BOUNTY ${amount:g}] {full_name}#{issue['number']} — {issue['title'][:80]}"
    body = (
        f"Bounty: ${amount:g}\n"
        f"Language: {language}\n"
        f"Score: {sc}\n"
        f"Link: {issue['html_url']}\n\n"
        f"---\n"
        f"Comment `/claim` on this issue to claim it.\n"
        f"Broker fee: {int(CFG['commission_rate'] * 100)}%."
    )
    response = gh_post(
        f"{API}/repos/{BOARD_REPO}/issues",
        {"title": title, "body": body, "labels": ["bounty", f"lang:{language.lower()}", "open"]},
    )
    return response.json()["number"]


def telegram_post(issue, amount, language, sc, board_number):
    if not (TELEGRAM_TOKEN and TELEGRAM_CHAT_ID):
        return
    text = (
        f"${amount:g} {language} · score {sc}\n"
        f"{issue['title'][:100]}\n"
        f"{issue['html_url']}\n"
        f"Claim: {CFG['board_url']}/issues/{board_number}"
    )
    requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "disable_web_page_preview": True},
        timeout=30,
    )


def notify_pending(seen):
    """Poste sur Telegram les primes déjà publiées sur le board mais pas encore annoncées."""
    if not CFG.get("telegram_new_bounties", False):
        return 0
    if not (TELEGRAM_TOKEN and TELEGRAM_CHAT_ID):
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
        telegram_post(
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
        match = re.search(r"(?:Langage|Language)\s*:\s*\**\s*([A-Za-z+#]+)", issue.get("body") or "")
        if match:
            lang_label = f"lang:{match.group(1).lower()}"
            if lang_label not in names:
                wanted.append(lang_label)
        if wanted:
            response = gh_post(
                f"{API}/repos/{BOARD_REPO}/issues/{issue['number']}/labels",
                {"labels": wanted},
            )
            if response.ok:
                fixed += 1
    return fixed


def sync_claimed(seen):
    """Ferme les issues du board dont l'issue d'origine est fermée (prime réglée)."""
    board_issues = gh_get(f"{API}/repos/{BOARD_REPO}/issues", {"labels": "claimed", "state": "all", "per_page": 100})
    known = {issue["number"] for issue in board_issues}
    for issue in gh_get(f"{API}/repos/{BOARD_REPO}/issues", {"state": "open", "per_page": 100}):
        if issue["number"] in known or issue.get("pull_request"):
            continue
        if (issue.get("title") or "").startswith("[BOUNTY"):
            board_issues.append(issue)
    rate = float(CFG.get("commission_rate", 0.10))
    solved = 0
    for board_issue in board_issues:
        labels = {label["name"] for label in board_issue.get("labels", [])}
        if "solved" in labels:
            continue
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
        claimed = "claimed" in labels
        owner_login = BOARD_REPO.split("/")[0].lower()
        assignee_login = ((board_issue.get("assignee") or {}).get("login") or "").lower()
        owner_claim = claimed and assignee_login == owner_login
        amount = 0.0
        for entry in seen.values():
            if entry.get("board") == board_issue["number"]:
                amount = float(entry.get("amount", 0.0))
                entry["solved"] = True
                entry["paid"] = bool(evidence)
                entry["paid_evidence"] = evidence
                if claimed and not owner_claim:
                    entry["commission"] = round(amount * rate, 2)
                entry["solved_at"] = datetime.now(timezone.utc).isoformat()
                break
        commission = round(amount * rate, 2)
        if not claimed:
            body = "Source issue closed, bounty paid. No claim on this issue."
        elif owner_claim:
            body = "Source issue closed. Owner claim: no broker fee."
        elif evidence:
            body = f"Bounty paid, payment confirmed ({evidence}). Broker fee due: ${commission:g}."
        else:
            body = (
                f"Source issue closed, no payment proof found. "
                f"Broker fee due: ${commission:g} (to confirm)."
            )
        gh_post(
            f"{API}/repos/{BOARD_REPO}/issues/{board_issue['number']}/comments",
            {"body": body},
        )
        gh_post(
            f"{API}/repos/{BOARD_REPO}/issues/{board_issue['number']}/labels",
            {"labels": ["solved"]},
        )
        gh_delete(f"{API}/repos/{BOARD_REPO}/issues/{board_issue['number']}/labels/open")
        gh_patch(
            f"{API}/repos/{BOARD_REPO}/issues/{board_issue['number']}",
            {"state": "closed"},
        )
        solved += 1
    return solved


def resolve_source_url(url, cache):
    """Suit un listing de board tiers jusqu'à la prime source (un seul niveau)."""
    if url in cache:
        return cache[url]
    resolved = url
    if url.startswith("https://github.com/") and f"/{BOARD_REPO}/" not in url:
        try:
            data = gh_get(url.replace("https://github.com/", f"{API}/repos/"))
        except requests.HTTPError:
            data = {}
        if isinstance(data, dict) and CLAIM_TEMPLATE_RX.search(data.get("body") or ""):
            match = re.search(r"https://github\.com/[^\s]+/issues/\d+", data.get("body") or "")
            if match:
                resolved = match.group(0)
    cache[url] = resolved
    return resolved


def dedupe_board(seen):
    """Ferme les doublons d'issues du board (même prime source) et réaligne seen.json."""
    issues = gh_get(f"{API}/repos/{BOARD_REPO}/issues", {"state": "open", "per_page": 100})
    by_url = {}
    cache = {}
    for issue in issues:
        if issue.get("pull_request") or not (issue.get("title") or "").startswith("[BOUNTY"):
            continue
        match = re.search(r"https://github\.com/[^\s]+/issues/\d+", issue.get("body") or "")
        if match:
            by_url.setdefault(resolve_source_url(match.group(0), cache), []).append(issue)
    closed = 0
    for url, group in by_url.items():
        if len(group) < 2:
            continue
        known = {entry.get("board") for entry in seen.values() if entry.get("url") == url}
        group.sort(key=lambda item: (item["number"] not in known, item["number"]))
        canonical = group[0]["number"]
        for duplicate in group[1:]:
            gh_post(
                f"{API}/repos/{BOARD_REPO}/issues/{duplicate['number']}/comments",
                {"body": f"Duplicate of #{canonical}, closed automatically."},
            )
            gh_patch(f"{API}/repos/{BOARD_REPO}/issues/{duplicate['number']}", {"state": "closed"})
            closed += 1
        for entry in seen.values():
            if entry.get("url") == url or entry.get("board") in {d["number"] for d in group[1:]}:
                entry["board"] = canonical
    return closed


def reopen_unsettled(seen=None):
    """Rouvre les issues claimed fermées par un merge de PR alors que la prime source est ouverte.

    Ne rouvre jamais une prime écartée au tri (verdict passed/rejected ou label wontfix) :
    un /claim tardif sur une issue fermée ne doit pas ressusciter une prime annulée.
    """
    discarded = {
        entry.get("board")
        for entry in (seen or {}).values()
        if entry.get("verdict") in {"passed", "rejected"}
    }
    board_issues = gh_get(f"{API}/repos/{BOARD_REPO}/issues", {"labels": "claimed", "state": "closed", "per_page": 100})
    reopened = 0
    for board_issue in board_issues:
        labels = {label["name"] for label in board_issue.get("labels", [])}
        if "solved" in labels or "wontfix" in labels or board_issue["number"] in discarded:
            continue
        match = re.search(r"https://github\.com/[^\s]+/issues/\d+", board_issue.get("body") or "")
        if not match:
            continue
        try:
            original = gh_get(match.group(0).replace("https://github.com/", f"{API}/repos/"))
        except requests.HTTPError:
            continue
        if original.get("state") == "closed":
            continue
        try:
            gh_patch(f"{API}/repos/{BOARD_REPO}/issues/{board_issue['number']}", {"state": "open"})
        except requests.HTTPError as exc:
            print(f"reopen: #{board_issue['number']} non rouverte — {exc}")
            continue
        reopened += 1
    return reopened


def close_rejected(seen):
    """Ferme les issues du board dont la prime a été écartée au tri (verdict passed/rejected).

    Si un dev avait réclamé la prime (commission due), la réclamation est annulée :
    commentaire explicite, label `claimed` retiré, commission `cancelled` (plus de relance).
    """
    closed = 0
    for entry in seen.values():
        if entry.get("verdict") not in {"passed", "rejected"}:
            continue
        if entry.get("claimed") and entry.get("commission_status") != "due":
            continue  # prime réclamée par le courtier lui-même (PR en cours) : on ne ferme pas
        number = entry.get("board")
        if not number:
            continue
        base = f"{API}/repos/{BOARD_REPO}/issues/{number}"
        claimed = entry.get("commission_status") == "due"
        if entry.get("board_closed") and not claimed:
            continue  # déjà close et annulée : idempotent
        if claimed:
            dev = entry.get("commission_dev")
            mention = f"@{dev} " if dev else ""
            if entry.get("board_closed"):
                body = (
                    f"⛔ {mention}your claim is void: this bounty was discarded at triage. "
                    "Assignee removed, no broker fee is due."
                )
            else:
                body = (
                    f"⛔ {mention}your claim is void: this bounty was discarded at triage "
                    "(unverified amount, third-party proposal without maintainer confirmation). "
                    "No work is expected and no broker fee is due. Sorry for the noise."
                )
        else:
            body = "⛔ Prime écartée au tri du courtier (montant non vérifié) — fermeture automatique."
        try:
            gh_post(f"{base}/comments", {"body": body})
            if claimed:
                gh_delete(f"{base}/labels/claimed")
                if dev:
                    gh_unassign(f"{base}/assignees", dev)
            gh_post(f"{base}/labels", {"labels": ["wontfix"]})
            gh_delete(f"{base}/labels/open")
            gh_patch(base, {"state": "closed"})
        except requests.HTTPError as exc:
            print(f"reject: #{number} non fermée — {exc}")
            continue
        if claimed:
            entry["commission_status"] = "cancelled"
        entry["board_closed"] = number
        closed += 1
    return closed


def tidy_closed_labels(seen, limit=25):
    """Hygiène des boards fermés : retire le label `open` résiduel (filtres trompeurs).

    Une issue `[BOUNTY …` fermée ne doit plus apparaître dans un filtre `label:open`.
    Les primes écartées reçoivent aussi `wontfix` si absent. Plafonné par passage (limite
    l'écriture API) : les passages suivants terminent le rattrapage.
    """
    try:
        issues = gh_get(
            f"{API}/repos/{BOARD_REPO}/issues",
            {"state": "closed", "labels": "open", "per_page": 100},
        )
    except requests.HTTPError:
        return 0
    if not isinstance(issues, list):
        return 0
    discarded = {
        entry.get("board")
        for entry in seen.values()
        if entry.get("verdict") in {"passed", "rejected"} and entry.get("board")
    }
    fixed = 0
    for issue in issues:
        if fixed >= limit:
            break
        if issue.get("pull_request") or not (issue.get("title") or "").startswith("[BOUNTY"):
            continue
        number = issue["number"]
        gh_delete(f"{API}/repos/{BOARD_REPO}/issues/{number}/labels/open")
        names = {label["name"] for label in issue.get("labels", [])}
        if number in discarded and "wontfix" not in names:
            gh_post(f"{API}/repos/{BOARD_REPO}/issues/{number}/labels", {"labels": ["wontfix"]})
        fixed += 1
        time.sleep(0.3)
    return fixed


def _parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def warn_token_expiry(state, today=None):
    """Alerte Telegram (1 fois par jour) quand le PAT classic approche de l'expiration."""
    today = today or datetime.now(timezone.utc).date()
    try:
        expiry = date.fromisoformat(TOKEN_EXPIRY)
    except ValueError:
        return 0
    days_left = (expiry - today).days
    if days_left < 0 or days_left > TOKEN_WARN_DAYS:
        return 0
    if state.get("last_warn") == today.isoformat():
        return 0
    state["last_warn"] = today.isoformat()
    notify.telegram(
        f"⚠️ PAT local « agent-bounty-board » (push git) expire dans {days_left} j "
        f"le {expiry}. À renouveler : Settings → Developer settings → Fine-grained tokens."
    )
    return 1


def _notif_api_headers():
    return {
        "Authorization": f"Bearer {NOTIF_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _notif_html_url(subject):
    """URL API du sujet → URL github.com cliquable."""
    url = (subject or {}).get("url") or ""
    return url.replace("https://api.github.com/repos/", "https://github.com/").replace("/pulls/", "/pull/")


def _ack_notification(notif):
    """Marque la notification comme lue ; retourne True si GitHub a acquitté."""
    try:
        resp = requests.patch(f"{API}/notifications/threads/{notif['id']}", headers=_notif_api_headers(), timeout=30)
    except requests.RequestException:
        return False
    return getattr(resp, "status_code", 500) < 300


def _is_ci_notification(reason, title):
    """Échec de workflow : déjà alerté (une fois par heure) par tools/notify_failure.py → jamais relayé ici."""
    return reason in {"ci_activity", "workflow_run"} or title.lower().startswith("run failed")


def _sync_notifications_inbox(state=None):
    """Boîte réelle : GET /notifications (non-lues), alerte Telegram, puis marque lu.

    Garde-fous anti-spam : les échecs de workflow sont acquittés sans message (l'alerte
    appartient à tools/notify_failure.py, dédupliquée) ; un fil déjà annoncé n'est jamais
    ré-annoncé même si le PATCH a échoué ; plafond de MAX_INBOX_ALERTS messages par passage.
    """
    try:
        items = gh.get_json(f"{API}/notifications", _notif_api_headers(), params={"all": "false", "per_page": 50})
    except requests.RequestException:
        return 0
    state = state if state is not None else {}
    announced = state.setdefault("inbox_announced", {})
    alerts = 0
    for notif in items if isinstance(items, list) else []:
        if not notif.get("unread", True):
            continue
        repo = (notif.get("repository") or {}).get("full_name") or "?"
        subject = notif.get("subject") or {}
        reason = notif.get("reason") or ""
        title = " ".join((subject.get("title") or "").split())[:200]
        link = _notif_html_url(subject)
        thread_id = str(notif.get("id") or "")
        if _is_ci_notification(reason, title) or (thread_id and thread_id in announced):
            if _ack_notification(notif):
                announced.pop(thread_id, None)
            continue
        if alerts >= MAX_INBOX_ALERTS:
            break
        notify.telegram(f"🔔 [{reason}] {repo} — {title} {link}")
        alerts += 1
        if _ack_notification(notif):
            announced.pop(thread_id, None)
        elif thread_id:
            announced[thread_id] = title[:80]  # PATCH refusé : on ne recommencera pas au prochain scan
    return alerts


def _search_threads(query, owner):
    """Résultats d'une recherche de fils ; une erreur réseau ne casse jamais le scan."""
    try:
        data = gh.get_json(
            f"{API}/search/issues",
            HEADERS,
            params={"q": query.format(owner=owner), "sort": "updated", "order": "desc", "per_page": 50},
        )
    except requests.RequestException:
        return []
    return data.get("items", [])


def sync_notifications(state, owner=None):
    """Veille de TOUTE la boîte : participating (involves), assigned, review-requested, mentions.

    L'API /notifications exige un scope utilisateur que la CI n'a pas : les mêmes fils
    sont reconstruits via la recherche, puis on alerte sur ce qui a bougé depuis le
    dernier passage — commentaire d'un tiers, review, changement d'état. Premier
    passage = amorçage silencieux (aucune alerte de rattrapage).
    """
    owner = owner or BOARD_REPO.split("/")[0]
    if NOTIF_TOKEN:
        return _sync_notifications_inbox(state)
    ignored = {owner.lower(), *NOTIF_IGNORED}
    threads = state.setdefault("threads", {})
    alerts = 0

    found = {}
    for query in NOTIF_QUERIES:
        for item in _search_threads(query, owner):
            key = f"{item['repository_url'].split('/repos/')[-1]}#{item['number']}"
            found.setdefault(key, item)

    for key, item in found.items():
        prev = threads.get(key)
        updated = item.get("updated_at") or ""
        if prev and prev.get("updated_at") == updated and prev.get("state") == item.get("state"):
            continue
        repo, _, num = key.partition("#")
        if item.get("comments_url"):
            try:
                got = gh_get(item["comments_url"], {"per_page": 100, "sort": "created", "direction": "desc"})
            except requests.RequestException:
                continue  # on retentera au prochain scan
            comments = got if isinstance(got, list) else []
        else:
            comments = []
        reviews = []
        if item.get("pull_request"):
            try:
                got = gh_get(f"{API}/repos/{repo}/pulls/{num}/reviews", {"per_page": 100})
                reviews = got if isinstance(got, list) else []
            except requests.RequestException:
                reviews = []
        last_comment = max((c.get("id") or 0 for c in comments), default=0)
        last_review = max((r.get("id") or 0 for r in reviews), default=0)
        if prev is None:
            threads[key] = {
                "updated_at": updated,
                "state": item.get("state"),
                "last_comment": last_comment,
                "last_review": last_review,
            }
            continue

        fresh = []
        for comment in comments:
            if (comment.get("id") or 0) <= (prev.get("last_comment") or 0):
                continue
            login = ((comment.get("user") or {}).get("login") or "")
            if login.lower() in ignored:
                continue
            body = " ".join((comment.get("body") or "").split())[:200]
            fresh.append(f"💬 {login} sur {key} : {body}")
        for review in reviews:
            if (review.get("id") or 0) <= (prev.get("last_review") or 0):
                continue
            login = ((review.get("user") or {}).get("login") or "")
            if login.lower() in ignored:
                continue
            fresh.append(f"🔎 review {review.get('state', '')} de {login} sur {key}")
        if item.get("state") != prev.get("state"):
            fresh.append(f"📌 {key} est passé {item.get('state')}")
        for text in fresh:
            notify.telegram(f"{text} {item.get('html_url', '')}")
            alerts += 1
        threads[key] = {
            "updated_at": updated,
            "state": item.get("state"),
            "last_comment": max(last_comment, prev.get("last_comment") or 0),
            "last_review": max(last_review, prev.get("last_review") or 0),
        }
    return alerts


def sync_commissions(seen):
    """Suit la commission courtier : due → déclarée (référence) → vérifiée (/paid)."""
    rate = float(CFG.get("commission_rate", 0.10))
    now = datetime.now(timezone.utc)
    changed = 0
    handled = set()  # plusieurs entrées peuvent pointer sur le même board (miroirs) : une seule relance
    discarded = {
        entry.get("board")
        for entry in seen.values()
        if entry.get("verdict") in {"passed", "rejected"}
    }  # prime écartée au tri : jamais de commission, même si un /claim a été accepté
    for entry in seen.values():
        board = entry.get("board")
        if not board or board in handled or entry.get("commission_status") in {"verified", "cancelled"}:
            continue
        if board in discarded:
            continue
        handled.add(board)
        commission = round(float(entry.get("amount", 0.0)) * rate, 2)
        if commission <= 0:
            continue
        try:
            comments = gh_get(f"{API}/repos/{BOARD_REPO}/issues/{board}/comments", {"per_page": 100})
        except requests.HTTPError:
            continue
        dev = None
        claimed_at = None
        reference = None
        confirmed = False
        owner_login = BOARD_REPO.split("/")[0].lower()
        for item in comments:
            body = item.get("body") or ""
            author_login = ((item.get("user") or {}).get("login") or "").lower()
            from_bot = author_login.endswith("[bot]") or author_login == owner_login
            match = CLAIMED_RX.search(body) if from_bot else None
            if match and not dev:
                dev = match.group(1)
                claimed_at = item.get("created_at")
            if payments.is_instruction(body):
                continue  # demande de paiement du broker, pas une preuve du dev
            found = payments.payment_reference(body)
            if found:
                reference = found
            # seul le propriétaire du board peut confirmer un paiement (/paid) — un tiers ne doit pas pouvoir
            # faire passer une commission en « verified » pour débloquer l'auto-merge
            author = ((item.get("user") or {}).get("login") or "").lower()
            if payments.marked_paid(body) and author == owner_login:
                confirmed = True
        if not dev:
            continue
        if dev.lower() == owner_login:
            continue  # claim du propriétaire du board : aucune commission
        entry["commission"] = commission
        entry["commission_dev"] = dev
        entry.setdefault("commission_status", "due")
        if claimed_at:
            entry.setdefault("commission_due_at", claimed_at)
        if confirmed:
            entry["commission_status"] = "verified"
            entry["commission_paid_at"] = now.isoformat()
            if reference:
                entry["commission_ref"] = reference
            gh_post(
                f"{API}/repos/{BOARD_REPO}/issues/{board}/comments",
                {"body": f"✅ Broker fee of ${commission:g} confirmed. Thanks @{dev}."},
            )
            changed += 1
            continue
        if reference:
            entry["commission_ref"] = reference
            entry["commission_status"] = "declared"
        if entry["commission_status"] == "due":
            due_at = _parse_dt(entry.get("commission_due_at"))
            reminded = _parse_dt(entry.get("reminded_at"))
            if (
                due_at
                and (now - due_at).total_seconds() >= REMIND_AFTER_HOURS * 3600
                and (not reminded or (now - reminded).total_seconds() >= REMIND_EVERY_HOURS * 3600)
            ):
                gh_post(
                    f"{API}/repos/{BOARD_REPO}/issues/{board}/comments",
                    {
                        "body": f"⏰ @{dev} reminder: the broker fee is still due.\n"
                        + payments.instructions(commission)
                    },
                )
                entry["reminded_at"] = now.isoformat()
                changed += 1
    return changed


def withdraw_pending_claims(seen):
    """Retire les commentaires d'auto_claim restés sans PR (file state/withdraw_pending.json).

    Seul CLAIM_TOKEN peut commenter sur un dépôt tiers : le retrait tourne donc dans
    bounty-scan, pas en local. La file est vidée au fur et à mesure des succès.
    """
    urls = load(WITHDRAW_FILE, [])
    if not urls:
        return 0
    from tools.withdraw_empty_auto_claims import headers, withdraw_entry

    hdrs = headers(CLAIM_TOKEN)
    remaining, done = [], 0
    for url in urls:
        entry = next((e for e in seen.values() if isinstance(e, dict) and e.get("url") == url), None)
        if entry is None or entry.get("claim_withdrawn_at"):
            continue
        time.sleep(0.5)
        if withdraw_entry(entry, hdrs):
            done += 1
        else:
            remaining.append(url)
    save(WITHDRAW_FILE, remaining)
    return done


def main():
    seen = load(SEEN_FILE, {})
    repos = load(REPOS_FILE, {})
    min_amount = CFG["min_amount"]
    niche = {language.lower() for language in CFG.get("languages", [])}
    created = 0

    seen_urls = {entry.get("url") for entry in seen.values()}
    live_urls = None
    for issue in search_bounties():
        key = str(issue["id"])
        if key in seen or issue.get("pull_request"):
            continue
        if (
            not is_fresh(issue)
            or is_mirror(issue)
            or is_fraud(issue)
            or is_question(issue)
            or is_claim_request(issue)
        ):
            continue
        full_name = issue["repository_url"].split("/repos/")[-1]
        # Ne jamais republier les issues du board lui-même (label bounty → boucle infinie)
        if full_name.lower() == BOARD_REPO.lower() or issue["html_url"] in seen_urls:
            continue
        labels_text = " ".join(label["name"] for label in issue.get("labels", []))
        text = f"{issue['title']}\n{issue.get('body') or ''}\n{labels_text}"
        amount = parse_amount(text)
        if amount < min_amount:
            continue
        info = repo_info(full_name, repos)
        language = info["lang"]
        if niche and language.lower() not in niche:
            continue
        sc = round(score(amount, issue.get("comments", 0), issue["created_at"]) * trust_factor(info), 1)
        if live_urls is None:
            live_urls = board_live_urls()
        if issue["html_url"] in live_urls:
            # Course entre deux scans (état périmé) : déjà sur le board → on adopte l’issue existante.
            seen[key] = {
                "board": live_urls[issue["html_url"]],
                "amount": amount,
                "lang": language,
                "score": sc,
                "url": issue["html_url"],
                "at": datetime.now(timezone.utc).isoformat(),
                "notified": True,
                "auto_claimed": False,
            }
            continue
        board_number = create_board_issue(issue, amount, language, sc)
        claimed = auto_claim(issue, amount)
        announce = bool(CFG.get("telegram_new_bounties", False))
        if announce:
            telegram_post(issue, amount, language, sc, board_number)
        seen[key] = {
            "board": board_number,
            "amount": amount,
            "lang": language,
            "score": sc,
            "url": issue["html_url"],
            "at": datetime.now(timezone.utc).isoformat(),
            "notified": bool(TELEGRAM_TOKEN and TELEGRAM_CHAT_ID) if announce else True,
            "auto_claimed": claimed,
        }
        created += 1
        time.sleep(1)

    labels_fixed = ensure_labels()
    deduped = dedupe_board(seen)
    rejected = close_rejected(seen)
    tidied = tidy_closed_labels(seen)
    reopened = reopen_unsettled(seen)
    solved = sync_claimed(seen)
    commissions = sync_commissions(seen)
    withdrawn = withdraw_pending_claims(seen)
    notified = notify_pending(seen)
    notif_state = load(NOTIFICATIONS_FILE, {})
    mentioned = sync_notifications(notif_state)
    save(NOTIFICATIONS_FILE, notif_state)
    expiry_state = load(EXPIRY_FILE, {})
    expiry_warned = warn_token_expiry(expiry_state)
    save(EXPIRY_FILE, expiry_state)
    save(SEEN_FILE, seen)
    save(REPOS_FILE, repos)
    print(
        f"{created} nouvelle(s) bounty(ies) publiée(s), {labels_fixed} label(s) réparé(s), "
        f"{deduped} doublon(s) fermé(s), {rejected} rejetée(s) fermée(s), {tidied} board(s) nettoyé(s), "
        f"{reopened} rouverte(s), {solved} réglée(s), {commissions} commission(s) mise(s) à jour, "
        f"{withdrawn} claim(s) vide(s) retiré(s), "
        f"{notified} annoncée(s) sur Telegram, {mentioned} notification(s) GitHub, "
        f"{expiry_warned} alerte expiration, {len(seen)} au total"
    )


if __name__ == "__main__":
    main()
