import importlib
import json
import sys
from pathlib import Path

import pytest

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

    importlib.reload(claim)
    return claim


def make_event(body="/claim", labels=("bounty",), assignee=None, user="dev1", number=4):
    return {
        "issue": {
            "number": number,
            "title": "[BOUNTY $3000] repo#1 — x",
            "labels": [{"name": l} for l in labels],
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


def test_claim_assigns_labels_and_comments(monkeypatch, tmp_path):
    claim = load_claim(monkeypatch, tmp_path, make_event())
    calls = capture_posts(claim)

    claim.main()

    urls = [c[0] for c in calls]
    assert any(u.endswith("/assignees") and p == {"assignees": ["dev1"]} for u, p in calls)
    assert any(u.endswith("/labels") and p == {"labels": ["claimed"]} for u, p in calls)
    comment = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
    assert "@dev1" in comment
    assert "$300" in comment
    assert "https://pay.example/x" in comment
    assert "USDT BEP20" in comment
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

    claim.main()

    assert len(calls) == 1
    assert calls[0][0].endswith("/comments")
    assert "Déjà réclamée" in calls[0][1]["body"]
    assert "@other" in calls[0][1]["body"]
