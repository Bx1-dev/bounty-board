"""Parcours complet d'un claim légitime, de bout en bout, sur une couche HTTP simulée.

Remplace l'ancien test_claim_e2e.py (généré par un bot : aucune assertion réelle) :
ici on traverse `main()` → `claim_issue()` → GitHub (POST/GET simulés) et on vérifie
l'état final : assignation, label `claimed`, commentaire de commission, puis le refus
du second réclamant.
"""

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class FakeGitHub:
    """Couche HTTP minimale : enregistre les écritures, sert les lectures par route."""

    def __init__(self, issue, search_items=(), comments=()):
        self.issue = issue
        self.search_items = list(search_items)
        self.comments = list(comments)
        self.posts = []
        self.patches = []

    def get(self, url, headers=None, params=None, timeout=None):
        if url.endswith("/pulls"):
            payload = self.search_items
        elif url.endswith("/comments"):
            payload = self.comments
        elif url.endswith("/issues/124"):
            payload = self.issue
        else:
            payload = {}

        class Resp:
            def raise_for_status(self):
                return None

            def json(self):
                return payload

        return Resp()

    def post(self, url, headers=None, json=None, timeout=None):
        self.posts.append((url, json))
        self._apply(url, json)

        class Resp:
            def raise_for_status(self):
                return None

            def json(self):
                return {}

        return Resp()

    def _apply(self, url, payload):
        """Rejoue l'effet d'une écriture pour que la seconde requête voie l'état à jour."""
        if url.endswith("/assignees") and payload:
            self.issue["assignee"] = {"login": payload["assignees"][0]}
        elif url.endswith("/labels") and payload:
            for name in payload.get("labels", []):
                self.issue["labels"].append({"name": name})
        elif url.endswith("/comments") and payload:
            self.comments.append({"body": payload["body"], "user": {"login": "github-actions[bot]"}})


def load_claim(monkeypatch, tmp_path, event):
    ev = tmp_path / "event.json"
    ev.write_text(json.dumps(event))
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "Bx1-dev/bounty-board")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(ev))
    monkeypatch.chdir(ROOT)
    import claim
    import notify

    importlib.reload(claim)
    monkeypatch.setattr(notify, "ENV_FILE", tmp_path / "none.env")
    return claim


def make_issue():
    return {
        "number": 124,
        "title": "[BOUNTY $25] bad-antics/lateralus-lang#2880 — [bounty] stdlib time/tz",
        "body": (
            "Bounty: $25\nLanguage: Python\nScore: 27.2\n"
            "Link: https://github.com/bad-antics/lateralus-lang/issues/2880\n\n---\n"
            "Comment `/claim` on this issue to claim it.\nBroker fee: 10%."
        ),
        "labels": [{"name": "bounty"}, {"name": "lang:python"}, {"name": "open"}],
        "assignee": None,
        "state": "open",
    }


def comment_event(user, issue=None):
    return {
        "issue": make_issue() if issue is None else issue,
        "comment": {"body": "/claim", "user": {"login": user}},
    }


def test_claim_complet_puis_refus_du_second_reclamant(monkeypatch, tmp_path, pay_config):
    github = FakeGitHub(
        make_issue(),
        search_items=[
            {
                "html_url": "https://github.com/bad-antics/lateralus-lang/pull/2901",
                "title": "fix(time): tz offset handling (#2880)",
                "body": "Closes #2880",
                "user": {"login": "dev1"},
            }
        ],
    )
    claim = load_claim(monkeypatch, tmp_path, comment_event("dev1"))
    monkeypatch.setattr(claim.requests, "get", github.get)
    monkeypatch.setattr(claim.requests, "post", github.post)

    claim.main()

    urls = [u for u, _ in github.posts]
    assert any(u.endswith("/issues/124/assignees") for u in urls)
    assert any(u.endswith("/issues/124/labels") for u in urls)
    assert any(u.endswith("/issues/124/comments") for u in urls)
    assert github.issue["assignee"] == {"login": "dev1"}
    assert "claimed" in [label["name"] for label in github.issue["labels"]]
    body = next(p["body"] for u, p in github.posts if u.endswith("/comments"))
    assert "@dev1" in body
    assert "https://github.com/bad-antics/lateralus-lang/pull/2901" in body
    assert "$2.5" in body
    assert pay_config["binance_uid"] in body

    # Second réclamant : l'issue est claimed, dev2 est refusé, rien n'est réécrit.
    claim2 = load_claim(monkeypatch, tmp_path, comment_event("dev2", github.issue))
    monkeypatch.setattr(claim2.requests, "get", github.get)
    monkeypatch.setattr(claim2.requests, "post", github.post)
    posts_before = len(github.posts)

    claim2.main()

    assert len(github.posts) == posts_before + 1
    last = github.posts[-1]
    assert last[0].endswith("/issues/124/comments")
    assert "Already claimed by @dev1" in last[1]["body"]
    assert github.issue["assignee"] == {"login": "dev1"}


def test_claim_sans_pr_source_ne_prend_rien(monkeypatch, tmp_path):
    github = FakeGitHub(make_issue(), search_items=[])
    claim = load_claim(monkeypatch, tmp_path, comment_event("dev1"))
    monkeypatch.setattr(claim.requests, "get", github.get)
    monkeypatch.setattr(claim.requests, "post", github.post)

    claim.main()

    assert [u for u, _ in github.posts] == ["https://api.github.com/repos/Bx1-dev/bounty-board/issues/124/comments"]
    deny = github.posts[0][1]["body"]
    assert "claim refused" in deny
    assert github.issue["assignee"] is None
    assert "claimed" not in [label["name"] for label in github.issue["labels"]]
