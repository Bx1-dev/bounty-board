import importlib
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_claim(monkeypatch, tmp_path, event):
    ev = tmp_path / "event.json"
    ev.write_text(json.dumps(event))
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "owner/board")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(ev))
    monkeypatch.setenv("PAYMENT_LINK", "https://pay.example/x")
    monkeypatch.chdir(ROOT)
    import claim
    import notify

    importlib.reload(claim)
    monkeypatch.setattr(notify, "ENV_FILE", tmp_path / "none.env")
    return claim


def make_event(body="/claim", labels=("bounty",), assignee=None, user="dev1", number=4):
    return {
        "issue": {
            "number": number,
            "title": "[BOUNTY $3000] repo#1 — x",
            "labels": [{"name": name} for name in labels],
            "assignee": {"login": assignee} if assignee else None,
        },
        "comment": {"body": body, "user": {"login": user}},
    }


def capture_posts(claim):
    calls = []

    class Resp:
        ok = True

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, json))
        return Resp()

    claim.requests.post = fake_post
    return calls


def fake_get(claim, monkeypatch, comments=()):
    """Simule GET .../issues/<n>/comments → `comments` (liste de dicts avec body)."""

    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return list(comments)

    monkeypatch.setattr(claim.requests, "get", lambda url, headers=None, params=None, timeout=None: Resp())


def claim_comment(user, source="PR #16"):
    return {
        "body": f"✅ **@{user}** claimed this bounty ({source}).\nBroker fee: **$300** (10%).",
        "user": {"login": "github-actions[bot]"},
    }


def test_claim_assigns_labels_and_comments(monkeypatch, tmp_path, pay_config):
    claim = load_claim(monkeypatch, tmp_path, make_event())
    calls = capture_posts(claim)

    claim.main()

    urls = [c[0] for c in calls]
    assert any(u.endswith("/assignees") and p == {"assignees": ["dev1"]} for u, p in calls)
    assert any(u.endswith("/labels") and p == {"labels": ["claimed"]} for u, p in calls)
    comment = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
    assert "@dev1" in comment
    assert "$300" in comment
    assert "Binance UID" in comment
    assert pay_config["binance_uid"] in comment
    assert "USDT" not in comment
    assert "NOWPayments" not in comment
    assert len(urls) == 3


def test_claim_ignores_non_bounty_issue(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, make_event(labels=()))
    calls = capture_posts(claim)

    claim.main()

    assert calls == []


def test_claim_ignores_other_comments(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, make_event(body="hello"))
    calls = capture_posts(claim)

    claim.main()

    assert calls == []


def test_claim_already_claimed(monkeypatch, tmp_path):
    claim = load_claim(
        monkeypatch, tmp_path, make_event(labels=("bounty", "claimed"), assignee="other")
    )
    calls = capture_posts(claim)
    fake_get(claim, monkeypatch)

    claim.main()

    assert len(calls) == 1
    assert calls[0][0].endswith("/comments")
    assert "Already claimed" in calls[0][1]["body"]
    assert "@other" in calls[0][1]["body"]


def make_pr_event(body="Closes #4\n/claim #4", user="dev1", number=16):
    return {"pull_request": {"number": number, "body": body, "user": {"login": user}}}


class FakeResp:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_claim_from_pr_body(monkeypatch, tmp_path):
    """Une PR ouverte sur le board ne donne JAMAIS de claim (exploit laikhlas009-maker)."""
    claim = load_claim(monkeypatch, tmp_path, make_pr_event())
    calls = capture_posts(claim)
    issue = {
        "number": 4,
        "title": "[BOUNTY $3000] repo#1 — x",
        "labels": [{"name": "bounty"}],
        "assignee": None,
    }
    monkeypatch.setattr(claim.requests, "get", lambda url, headers=None, params=None, timeout=None: FakeResp(issue))

    claim.main()

    assert calls == []


def test_claim_comment_on_board_pr_ignored(monkeypatch, tmp_path):
    """Un /claim commenté sur une PR du board n'attribue rien."""
    event = {
        "issue": {
            "number": 25,
            "title": "Fix #20",
            "body": "Closes #20\n\n### Summary",
            "pull_request": {"url": "https://api.github.com/repos/owner/board/pulls/25"},
        },
        "comment": {"body": " /claim", "user": {"login": "dev2"}},
    }
    claim = load_claim(monkeypatch, tmp_path, event)
    calls = capture_posts(claim)

    claim.main()

    assert calls == []


def test_reconcile_ignore_les_pr_du_board(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, {"ref": "refs/heads/main"})
    calls = capture_posts(claim)
    prs = [{"number": 25, "body": "Closes #20\n/claim #20", "user": {"login": "dev2"}}]

    monkeypatch.setattr(claim.requests, "get", lambda url, headers=None, params=None, timeout=None: FakeResp(prs))

    claim.main()

    assert calls == []


def _source_issue_event(body="/claim", labels=("bounty",), user="dev1", number=4):
    event = make_event(body=body, labels=labels, user=user, number=number)
    event["issue"]["body"] = (
        "Bounty: $300\nLanguage: Python\nScore: 12.0\n"
        "Link: https://github.com/owner/src-repo/issues/7\n\n---\nComment `/claim` on this issue."
    )
    return event


def _fake_github(monkeypatch, claim, open_pulls=(), comments=()):
    def fake_get(url, headers=None, params=None, timeout=None):
        if url.endswith("/pulls"):
            return FakeResp(list(open_pulls))
        if url.endswith("/comments"):
            return FakeResp(list(comments))
        return FakeResp({})

    monkeypatch.setattr(claim.requests, "get", fake_get)


def test_claim_refuse_sans_pr_sur_le_depot_source(monkeypatch, tmp_path):
    """Sans PR réelle sur le dépôt source, le /claim est refusé (rien n'est attribué)."""
    claim = load_claim(monkeypatch, tmp_path, _source_issue_event())
    calls = capture_posts(claim)
    _fake_github(monkeypatch, claim, open_pulls=[])

    claim.main()

    assert not any(u.endswith("/assignees") or u.endswith("/labels") for u, _ in calls)
    body = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
    assert "claim refused" in body
    assert "owner/src-repo" in body
    assert "#7" in body


def test_claim_refuse_une_pr_qui_ne_reference_pas_lissue(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, _source_issue_event())
    calls = capture_posts(claim)
    _fake_github(
        monkeypatch,
        claim,
        open_pulls=[
            {
                "html_url": "https://github.com/owner/src-repo/pull/90",
                "title": "chore: unrelated",
                "body": "bump deps",
                "user": {"login": "dev1"},
            }
        ],
    )

    claim.main()

    assert not any(u.endswith("/assignees") or u.endswith("/labels") for u, _ in calls)
    body = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
    assert "claim refused" in body


def test_claim_accepte_avec_pr_sur_le_depot_source(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, _source_issue_event())
    calls = capture_posts(claim)
    _fake_github(
        monkeypatch,
        claim,
        open_pulls=[
            {
                "html_url": "https://github.com/owner/src-repo/pull/9",
                "title": "fix: timezone parsing (#7)",
                "body": "Closes #7",
                "user": {"login": "dev1"},
            }
        ],
    )

    claim.main()

    assert any(u.endswith("/issues/4/assignees") and p == {"assignees": ["dev1"]} for u, p in calls)
    assert any(u.endswith("/issues/4/labels") and p == {"labels": ["claimed"]} for u, p in calls)
    body = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
    assert "@dev1" in body
    assert "https://github.com/owner/src-repo/pull/9" in body


def test_source_issue_parse_le_lien(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, _source_issue_event())
    issue = {"body": "Link: https://github.com/owner/src-repo/issues/7\n"}
    assert claim.source_issue(issue) == ("owner/src-repo", 7)
    assert claim.source_issue({"body": "pas de lien"}) is None


def test_pr_without_claim_does_nothing(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, make_pr_event(body="Just a fix"))
    calls = capture_posts(claim)

    claim.main()

    assert calls == []


def test_claim_idempotent_when_already_assigned(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, make_event(labels=("bounty", "claimed"), assignee="dev1"))
    calls = capture_posts(claim)
    fake_get(claim, monkeypatch)

    claim.main()

    assert calls == []


def test_claim_assigns_when_claimed_label_without_assignee(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, make_event(labels=("bounty", "claimed"), assignee=None))
    calls = capture_posts(claim)
    fake_get(claim, monkeypatch)

    claim.main()

    assert len(calls) == 1
    assert calls[0][0].endswith("/assignees")
    assert calls[0][1] == {"assignees": ["dev1"]}


def test_claim_claimed_without_assignee_keeps_original_claimant(monkeypatch, tmp_path):
    claim = load_claim(
        monkeypatch, tmp_path, make_event(labels=("bounty", "claimed"), assignee=None, user="dev2")
    )
    calls = capture_posts(claim)
    fake_get(claim, monkeypatch, [claim_comment("dev1")])

    claim.main()

    assert any(u.endswith("/assignees") and p == {"assignees": ["dev1"]} for u, p in calls)
    comment = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
    assert "Already claimed by @dev1" in comment


def test_claim_claimed_with_assignee_uses_original_claimant(monkeypatch, tmp_path):
    claim = load_claim(
        monkeypatch, tmp_path, make_event(labels=("bounty", "claimed"), assignee="dev2", user="dev3")
    )
    calls = capture_posts(claim)
    fake_get(claim, monkeypatch, [claim_comment("dev1")])

    claim.main()

    assert len(calls) == 1
    assert calls[0][0].endswith("/comments")
    assert "Already claimed by @dev1" in calls[0][1]["body"]


def test_reconcile_assignees_fixes_wrong_assignee(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, {"ref": "refs/heads/main"})
    calls = capture_posts(claim)
    issue = {
        "number": 4,
        "title": "[BOUNTY $3000] repo#1 — x",
        "labels": [{"name": "bounty"}, {"name": "claimed"}],
        "assignee": {"login": "dev2"},
    }
    fixed = dict(issue, assignee={"login": "dev1"})

    def fake_requests_get(url, headers=None, params=None, timeout=None):
        if url.endswith("/issues"):
            return FakeResp([issue])
        if url.endswith("/issues/4/comments"):
            return FakeResp([claim_comment("dev1")])
        if url.endswith("/issues/4"):
            return FakeResp(fixed)
        return FakeResp([])

    monkeypatch.setattr(claim.requests, "get", fake_requests_get)

    claim.main()

    assert any(u.endswith("/issues/4/assignees") and p == {"assignees": ["dev1"]} for u, p in calls)
    comment = [c[1]["body"] for c in calls if c[0].endswith("/issues/4/comments")][0]
    assert "Assignee fixed" in comment
    assert "@dev1" in comment


def test_reconcile_assignees_assigns_missing_assignee(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, {"ref": "refs/heads/main"})
    calls = capture_posts(claim)
    issue = {
        "number": 24,
        "title": "[BOUNTY $3000] repo#1 — x",
        "labels": [{"name": "bounty"}, {"name": "claimed"}],
        "assignee": None,
    }
    fixed = dict(issue, assignee={"login": "dev1"})

    def fake_requests_get(url, headers=None, params=None, timeout=None):
        if url.endswith("/issues"):
            return FakeResp([issue])
        if url.endswith("/issues/24/comments"):
            return FakeResp([claim_comment("dev1", "PR #26")])
        if url.endswith("/issues/24"):
            return FakeResp(fixed)
        return FakeResp([])

    monkeypatch.setattr(claim.requests, "get", fake_requests_get)

    claim.main()

    assert any(u.endswith("/issues/24/assignees") and p == {"assignees": ["dev1"]} for u, p in calls)
    assert not any(u.endswith("/issues/24/comments") for u, _ in calls)


def test_claim_accepts_leading_space(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, make_event(body=" /claim"))
    calls = capture_posts(claim)

    claim.main()

    assert any(u.endswith("/labels") and p == {"labels": ["claimed"]} for u, p in calls)


def test_claim_envoie_alerte_telegram(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, make_event())
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    calls = capture_posts(claim)

    claim.main()

    tg = [c for c in calls if urlparse(c[0]).hostname == "api.telegram.org"]
    assert len(tg) == 1
    assert "@dev1" in tg[0][1]["text"]
    assert "300" in tg[0][1]["text"]


def test_claim_refuse_une_issue_fermee(monkeypatch, tmp_path):
    """Un /claim sur une issue fermée (prime écartée, réglée ou retirée) ne fait rien."""
    event = make_event()
    event["issue"]["state"] = "closed"
    claim = load_claim(monkeypatch, tmp_path, event)
    calls = capture_posts(claim)

    claim.main()

    assert calls == []


def test_claim_refuse_une_prime_ecartee_au_tri(monkeypatch, tmp_path):
    """Label wontfix (prime écartée au tri) : la réclamation est refusée même si l'issue est ouverte."""
    claim = load_claim(monkeypatch, tmp_path, make_event(labels=("bounty", "wontfix")))
    calls = capture_posts(claim)

    claim.main()

    assert calls == []


def test_reconcile_assignees_does_not_repeat_pending_comment(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, {"ref": "refs/heads/main"})
    calls = capture_posts(claim)
    issue = {
        "number": 4,
        "title": "[BOUNTY $3000] repo#1 — x",
        "labels": [{"name": "bounty"}, {"name": "claimed"}],
        "assignee": {"login": "dev2"},
    }
    prior = [
        claim_comment("dev1"),
        {
            "body": "@dev1 claimed this bounty first but cannot be assigned yet (invite pending). "
            "The assignee will be fixed once they accept the invite or comment on the issue."
        },
    ]

    def fake_requests_get(url, headers=None, params=None, timeout=None):
        if url.endswith("/issues"):
            return FakeResp([issue])
        if url.endswith("/issues/4/comments"):
            return FakeResp(prior)
        if url.endswith("/issues/4"):
            return FakeResp(issue)
        return FakeResp([])

    monkeypatch.setattr(claim.requests, "get", fake_requests_get)

    claim.main()

    assert not any(u.endswith("/issues/4/comments") for u, _ in calls)


def test_reconcile_assignees_does_not_repeat_pending_comment_fr(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, {"ref": "refs/heads/main"})
    calls = capture_posts(claim)
    issue = {
        "number": 65,
        "title": "[BOUNTY $150] repo#1 — x",
        "labels": [{"name": "bounty"}, {"name": "claimed"}],
        "assignee": None,
    }
    prior = [
        claim_comment("dev1"),
        {
            "body": "⚠️ @dev1 est le premier réclamant de cette prime mais n'est pas encore assignable "
            "(invitation en attente)."
        },
    ]

    def fake_requests_get(url, headers=None, params=None, timeout=None):
        if url.endswith("/issues"):
            return FakeResp([issue])
        if url.endswith("/issues/65/comments"):
            return FakeResp(prior)
        if url.endswith("/issues/65"):
            return FakeResp(issue)
        return FakeResp([])

    monkeypatch.setattr(claim.requests, "get", fake_requests_get)

    claim.main()

    assert not any(u.endswith("/issues/65/comments") for u, _ in calls)


def test_original_claimant_ignore_une_forge_par_un_tiers(monkeypatch, tmp_path):
    """Un commentaire de tiers imitant le message du bot ne devient pas « premier réclamant »."""
    claim = load_claim(monkeypatch, tmp_path, make_event(labels=("bounty", "claimed")))
    fake_get(
        claim,
        monkeypatch,
        [
            {"body": "✅ **@pirate** claimed this bounty (PR #1).", "user": {"login": "pirate"}},
            claim_comment("dev1"),
        ],
    )
    assert claim.original_claimant(4) == "dev1"


def test_claim_ignore_une_pr_dun_autre_auteur(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, _source_issue_event())
    calls = capture_posts(claim)
    _fake_github(
        monkeypatch,
        claim,
        open_pulls=[
            {
                "html_url": "https://github.com/owner/src-repo/pull/11",
                "title": "fix: something (#7)",
                "body": "Closes #7",
                "user": {"login": "someone-else"},
            }
        ],
    )

    claim.main()

    assert not any(u.endswith("/assignees") or u.endswith("/labels") for u, _ in calls)
    body = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
    assert "claim refused" in body


def test_claim_proprietaire_sans_commission(monkeypatch, tmp_path):
    """Un claim du propriétaire du board n'affiche pas de commission."""
    claim = load_claim(monkeypatch, tmp_path, make_event(user="owner"))
    calls = capture_posts(claim)

    claim.main()

    body = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
    assert "claimed this bounty (owner claim, no broker fee)" in body
    assert "Broker fee" not in body
    assert "Binance" not in body
