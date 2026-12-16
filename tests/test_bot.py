import importlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "owner/board")
    monkeypatch.chdir(ROOT)
    yield


@pytest.fixture()
def bot(env):
    import bot as bot_module

    importlib.reload(bot_module)
    return bot_module


def test_parse_amount_variants(bot):
    assert bot.parse_amount("Fix bug [Bounty $3000]") == 3000
    assert bot.parse_amount("1,500 USD reward") == 1500
    assert bot.parse_amount("💎 500") == 500
    assert bot.parse_amount("200 €") == 200
    assert bot.parse_amount("no amount here") == 0


def test_score_fresh_vs_old(bot):
    now = datetime.now(timezone.utc)
    fresh = bot.score(1000, 0, now.isoformat())
    old = bot.score(1000, 0, (now - timedelta(days=10)).isoformat())
    assert fresh == pytest.approx(2000, rel=0.05)
    assert old == 1000.0
    assert bot.score(1000, 3, (now - timedelta(days=10)).isoformat()) == 250.0


def test_main_skips_board_and_seen_and_publishes_new(bot, tmp_path, monkeypatch):
    seen = {
        "111": {
            "board": 1,
            "amount": 500,
            "lang": "Python",
            "score": 500,
            "url": "https://github.com/a/b/issues/1",
            "at": "x",
        }
    }
    monkeypatch.setattr(bot, "SEEN_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(bot, "REPOS_FILE", tmp_path / "repos.json")
    bot.save(bot.SEEN_FILE, seen)
    bot.save(bot.REPOS_FILE, {"a/b": "Python"})

    issues = [
        {  # déjà vu
            "id": 111,
            "repository_url": "https://api.github.com/repos/a/b",
            "html_url": "https://github.com/a/b/issues/1",
            "title": "x",
            "body": "",
            "labels": [],
            "comments": 0,
            "created_at": "2026-12-16T00:00:00Z",
            "number": 1,
        },
        {  # issue du board : ne doit jamais être republiée
            "id": 222,
            "repository_url": "https://api.github.com/repos/owner/board",
            "html_url": "https://github.com/owner/board/issues/5",
            "title": "[BOUNTY $500] a/b#2",
            "body": "",
            "labels": [{"name": "bounty"}],
            "comments": 0,
            "created_at": "2026-12-16T00:00:00Z",
            "number": 5,
        },
        {  # nouvelle prime
            "id": 333,
            "repository_url": "https://api.github.com/repos/a/b",
            "html_url": "https://github.com/a/b/issues/3",
            "title": "Fix [Bounty $800]",
            "body": "",
            "labels": [],
            "comments": 0,
            "created_at": "2026-12-16T00:00:00Z",
            "number": 3,
        },
    ]
    monkeypatch.setattr(bot, "search_bounties", lambda: issues)
    monkeypatch.setattr(bot, "ensure_labels", lambda: 0)
    monkeypatch.setattr(bot, "sync_claimed", lambda s: 0)
    created = []
    monkeypatch.setattr(
        bot, "create_board_issue", lambda i, a, lang, s: created.append((i["id"], a, lang, s)) or 42
    )
    posted = []
    monkeypatch.setattr(bot, "discord_post", lambda i, a, lang, s, n: posted.append(n))

    bot.main()

    assert [c[0] for c in created] == [333]
    assert created[0][1] == 800
    assert posted == [42]
    saved = json.loads(bot.SEEN_FILE.read_text())
    assert "333" in saved and saved["333"]["board"] == 42


def test_sync_claimed_marks_solved(bot, monkeypatch):
    seen = {
        "333": {
            "board": 42,
            "amount": 800,
            "lang": "Python",
            "score": 800,
            "url": "https://github.com/a/b/issues/3",
            "at": "x",
        }
    }
    calls = []

    def fake_gh_get(url, params=None):
        if url.endswith("/issues") and params and params.get("labels") == "claimed":
            return [{"number": 42, "body": "**Lien :** https://github.com/a/b/issues/3"}]
        if url.endswith("/repos/a/b/issues/3"):
            return {"state": "closed"}
        if url.endswith("/repos/a/b/issues/3/comments"):
            return [
                {
                    "body": "Bounty paid ✅ tx 0xabc123def456",
                    "html_url": "https://github.com/a/b/issues/3#issuecomment-1",
                }
            ]
        raise AssertionError(url)

    monkeypatch.setattr(bot, "gh_get", fake_gh_get)

    class Resp:
        ok = True

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(("POST", url, json))
        return Resp()

    def fake_patch(url, headers=None, json=None, timeout=None):
        calls.append(("PATCH", url, json))
        return Resp()

    monkeypatch.setattr(bot.requests, "post", fake_post)
    monkeypatch.setattr(bot.requests, "patch", fake_patch)

    assert bot.sync_claimed(seen) == 1
    assert seen["333"]["solved"] is True
    assert seen["333"]["paid"] is True
    assert seen["333"]["commission"] == 80.0
    assert any(c[0] == "PATCH" and c[2] == {"state": "closed"} for c in calls)
    comment = [c[2]["body"] for c in calls if c[0] == "POST" and c[1].endswith("/comments")][0]
    assert "paiement confirmé" in comment


def test_sync_claimed_flags_missing_payment_evidence(bot, monkeypatch):
    seen = {
        "333": {
            "board": 42,
            "amount": 800,
            "lang": "Python",
            "score": 800,
            "url": "https://github.com/a/b/issues/3",
            "at": "x",
        }
    }
    calls = []

    def fake_gh_get(url, params=None):
        if url.endswith("/issues") and params and params.get("labels") == "claimed":
            return [{"number": 42, "body": "**Lien :** https://github.com/a/b/issues/3"}]
        if url.endswith("/repos/a/b/issues/3"):
            return {"state": "closed"}
        if url.endswith("/repos/a/b/issues/3/comments"):
            return [{"body": "Thanks, closing.", "html_url": "https://github.com/a/b/issues/3#issuecomment-2"}]
        raise AssertionError(url)

    monkeypatch.setattr(bot, "gh_get", fake_gh_get)

    class Resp:
        ok = True

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(("POST", url, json))
        return Resp()

    def fake_patch(url, headers=None, json=None, timeout=None):
        calls.append(("PATCH", url, json))
        return Resp()

    monkeypatch.setattr(bot.requests, "post", fake_post)
    monkeypatch.setattr(bot.requests, "patch", fake_patch)

    assert bot.sync_claimed(seen) == 1
    assert seen["333"]["paid"] is False
    comment = [c[2]["body"] for c in calls if c[0] == "POST" and c[1].endswith("/comments")][0]
    assert "preuve de paiement non détectée" in comment


def test_notify_pending_posts_unannounced_once(bot, monkeypatch):
    monkeypatch.setattr(bot, "DISCORD", "https://discord.example/webhook")
    seen = {
        "1": {
            "board": 1,
            "amount": 500,
            "lang": "Python",
            "score": 500,
            "url": "https://github.com/a/b/issues/1",
            "notified": True,
        },
        "2": {
            "board": 2,
            "amount": 800,
            "lang": "Python",
            "score": 800,
            "url": "https://github.com/a/b/issues/2",
        },
    }
    monkeypatch.setattr(
        bot,
        "gh_get",
        lambda url, params=None: {
            "title": "Fix [Bounty $800]",
            "html_url": url.replace("https://api.github.com/repos/", "https://github.com/"),
        },
    )
    posted = []
    monkeypatch.setattr(bot, "discord_post", lambda i, a, lang, s, n: posted.append((n, a)))
    monkeypatch.setattr(bot.time, "sleep", lambda s: None)

    assert bot.notify_pending(seen) == 1
    assert posted == [(2, 800.0)]
    assert seen["2"]["notified"] is True
    assert bot.notify_pending(seen) == 0


def test_notify_pending_noop_without_webhook(bot, monkeypatch):
    monkeypatch.setattr(bot, "DISCORD", "")
    seen = {"2": {"board": 2, "amount": 800, "lang": "Python", "score": 800, "url": "https://github.com/a/b/issues/2"}}
    assert bot.notify_pending(seen) == 0
    assert "notified" not in seen["2"]
