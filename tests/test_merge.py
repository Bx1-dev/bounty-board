import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_merge(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "owner/board")
    import merge
    import notify

    importlib.reload(merge)
    monkeypatch.setattr(notify, "ENV_FILE", Path("/nonexistent/.env"))
    return merge


class Resp:
    status_code = 200

    def json(self):
        return {"data": {"mergePullRequest": {"pullRequest": {"merged": True}}}}


def test_merge_merges_claimant_green_pr(monkeypatch, tmp_path):
    import json

    merge = load_merge(monkeypatch)
    seen = tmp_path / "seen.json"
    seen.write_text(json.dumps({"1": {"board": 4, "commission": 300, "commission_status": "verified"}}))
    monkeypatch.setattr(merge, "SEEN_FILE", seen)
    pr = {
        "number": 16,
        "node_id": "PR_16",
        "draft": False,
        "author_association": "OWNER",
        "user": {"login": "dev1"},
        "body": "Closes #4 /claim #4",
        "head": {"sha": "abc"},
    }
    issue = {"number": 4, "state": "open", "labels": [{"name": "claimed"}], "assignee": None}
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": {"login": "github-actions[bot]"}}]
    runs = {
        "workflow_runs": [
            {"name": "tests", "head_sha": "abc", "conclusion": "success", "created_at": "2026-12-16T00:00:00Z"}
        ]
    }

    def fake_get(url, params=None):
        if url.endswith("/pulls"):
            return [pr]
        if url.endswith("/pulls/16/files"):
            return [{"filename": "solution.py"}]
        if url.endswith("/pulls/16"):
            return {"mergeable_state": "clean"}
        if url.endswith("/issues/4"):
            return issue
        if url.endswith("/issues/4/comments"):
            return comments
        if url.endswith("/actions/runs"):
            return runs
        raise AssertionError(url)

    monkeypatch.setattr(merge, "gh_get", fake_get)
    posts, patches = [], []
    monkeypatch.setattr(merge.gh, "post_json", lambda url, headers, payload: posts.append((url, payload)) or Resp())
    monkeypatch.setattr(merge.gh, "patch_json", lambda url, headers, payload: patches.append((url, payload)) or Resp())

    assert merge.main() == [16]
    assert posts[0][0].endswith("/graphql")
    assert posts[0][1]["variables"] == {"id": "PR_16"}
    assert patches[0][0].endswith("/issues/4")
    assert patches[0][1]["state"] == "closed"
    assert any("merged" in p["body"] for _, p in posts[1:])


def test_merge_skips_non_claimant(monkeypatch):
    merge = load_merge(monkeypatch)
    pr = {"number": 32, "draft": False,
        "author_association": "OWNER", "user": {"login": "dev2"}, "body": "Fixes #4", "head": {"sha": "abc"}}
    issue = {"number": 4, "state": "open", "labels": [{"name": "claimed"}], "assignee": None}
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": {"login": "github-actions[bot]"}}]

    def fake_get(url, params=None):
        if url.endswith("/pulls"):
            return [pr]
        if url.endswith("/pulls/32"):
            return {"mergeable_state": "clean"}
        if url.endswith("/issues/4"):
            return issue
        if url.endswith("/issues/4/comments"):
            return comments
        if url.endswith("/actions/runs"):
            return {"workflow_runs": []}
        raise AssertionError(url)

    monkeypatch.setattr(merge, "gh_get", fake_get)
    monkeypatch.setattr(merge.gh, "post_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("merge")))
    assert merge.main() == []


def test_merge_skips_red_or_draft(monkeypatch):
    merge = load_merge(monkeypatch)
    pr = {"number": 16, "draft": False,
        "author_association": "OWNER", "user": {"login": "dev1"}, "body": "Closes #4", "head": {"sha": "abc"}}
    issue = {"number": 4, "state": "open", "labels": [{"name": "claimed"}], "assignee": None}
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": {"login": "github-actions[bot]"}}]
    runs = {"workflow_runs": [{"name": "tests", "head_sha": "abc", "conclusion": "failure"}]}

    def fake_get(url, params=None):
        if url.endswith("/pulls"):
            return [pr]
        if url.endswith("/pulls/16/files"):
            return [{"filename": "solution.py"}]
        if url.endswith("/pulls/16"):
            return {"mergeable_state": "clean"}
        if url.endswith("/issues/4"):
            return issue
        if url.endswith("/issues/4/comments"):
            return comments
        if url.endswith("/actions/runs"):
            return runs
        raise AssertionError(url)

    monkeypatch.setattr(merge, "gh_get", fake_get)
    monkeypatch.setattr(merge.gh, "post_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("merge")))
    assert merge.main() == []


def test_merge_waits_for_commission_and_reminds_once(monkeypatch, tmp_path, pay_config):
    import json

    merge = load_merge(monkeypatch)
    seen = tmp_path / "seen.json"
    entry = {"board": 4, "commission": 300, "commission_dev": "dev1", "commission_status": "due"}
    seen.write_text(json.dumps({"1": entry}))
    monkeypatch.setattr(merge, "SEEN_FILE", seen)
    monkeypatch.setattr(merge, "PAYMENT_LINK", "0xabc")
    pr = {
        "number": 16,
        "node_id": "PR_16",
        "draft": False,
        "author_association": "OWNER",
        "user": {"login": "dev1"},
        "body": "/claim #4",
        "head": {"sha": "abc"},
    }
    issue = {"number": 4, "state": "open", "labels": [{"name": "claimed"}], "assignee": None}
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": {"login": "github-actions[bot]"}}]
    runs = {"workflow_runs": [{"name": "tests", "head_sha": "abc", "conclusion": "success", "created_at": "x"}]}

    def fake_get(url, params=None):
        if url.endswith("/pulls"):
            return [pr]
        if url.endswith("/pulls/16/files"):
            return [{"filename": "solution.py"}]
        if url.endswith("/pulls/16"):
            return {"mergeable_state": "clean"}
        if url.endswith("/issues/4"):
            return issue
        if url.endswith("/issues/4/comments"):
            return comments
        if url.endswith("/actions/runs"):
            return runs
        raise AssertionError(url)

    monkeypatch.setattr(merge, "gh_get", fake_get)
    posts = []
    monkeypatch.setattr(merge.gh, "post_json", lambda url, headers, payload: posts.append((url, payload)) or Resp())

    assert merge.main() == []
    assert len(posts) == 1 and "Broker fee" in posts[0][1]["body"]
    assert "Binance UID" in posts[0][1]["body"]
    assert pay_config["binance_uid"] in posts[0][1]["body"]
    assert "USDT" not in posts[0][1]["body"]

    comments.append({"body": posts[0][1]["body"]})
    assert merge.main() == []
    assert len(posts) == 1  # pas de second rappel


def test_merge_waits_when_commission_declared(monkeypatch, tmp_path):
    import json

    merge = load_merge(monkeypatch)
    seen = tmp_path / "seen.json"
    seen.write_text(json.dumps({"1": {"board": 4, "commission": 300, "commission_status": "declared"}}))
    monkeypatch.setattr(merge, "SEEN_FILE", seen)
    pr = {
        "number": 16,
        "node_id": "PR_16",
        "draft": False,
        "author_association": "OWNER",
        "user": {"login": "dev1"},
        "body": "/claim #4",
        "head": {"sha": "abc"},
    }
    issue = {"number": 4, "state": "open", "labels": [{"name": "claimed"}], "assignee": None}
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": {"login": "github-actions[bot]"}}]
    runs = {"workflow_runs": [{"name": "tests", "head_sha": "abc", "conclusion": "success", "created_at": "x"}]}

    def fake_get(url, params=None):
        if url.endswith("/pulls"):
            return [pr]
        if url.endswith("/pulls/16/files"):
            return [{"filename": "solution.py"}]
        if url.endswith("/pulls/16"):
            return {"mergeable_state": "clean"}
        if url.endswith("/issues/4"):
            return issue
        if url.endswith("/issues/4/comments"):
            return comments
        if url.endswith("/actions/runs"):
            return runs
        raise AssertionError(url)

    monkeypatch.setattr(merge, "gh_get", fake_get)
    posts = []
    monkeypatch.setattr(merge.gh, "post_json", lambda url, headers, payload: posts.append((url, payload)) or Resp())
    monkeypatch.setattr(merge.gh, "patch_json", lambda url, headers, payload: Resp())

    assert merge.main() == []
    assert posts and not any(url.endswith("/graphql") for url, _ in posts)
    assert "Broker fee due before merge" in posts[0][1]["body"]


def test_merge_refuses_pr_touching_sensitive_path(monkeypatch, tmp_path):
    import json

    merge = load_merge(monkeypatch)
    seen = tmp_path / "seen.json"
    seen.write_text(json.dumps({"1": {"board": 4, "commission": 300, "commission_status": "verified"}}))
    monkeypatch.setattr(merge, "SEEN_FILE", seen)
    pr = {
        "number": 16,
        "node_id": "PR_16",
        "draft": False,
        "author_association": "OWNER",
        "user": {"login": "dev1"},
        "body": "Closes #4 /claim #4",
        "head": {"sha": "abc"},
    }
    issue = {"number": 4, "state": "open", "labels": [{"name": "claimed"}], "assignee": None}
    comments = [{"body": "✅ **@dev1** claimed this bounty (PR #16).", "user": {"login": "github-actions[bot]"}}]
    runs = {"workflow_runs": [{"name": "tests", "head_sha": "abc", "conclusion": "success", "created_at": "x"}]}

    def fake_get(url, params=None):
        if url.endswith("/pulls"):
            return [pr]
        if url.endswith("/pulls/16/files"):
            return [{"filename": ".github/workflows/bounty.yml"}]
        if url.endswith("/pulls/16/files"):
            return [{"filename": "solution.py"}]
        if url.endswith("/pulls/16"):
            return {"mergeable_state": "clean"}
        if url.endswith("/issues/4"):
            return issue
        if url.endswith("/issues/4/comments"):
            return comments
        if url.endswith("/actions/runs"):
            return runs
        raise AssertionError(url)

    monkeypatch.setattr(merge, "gh_get", fake_get)
    monkeypatch.setattr(merge.gh, "post_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("merge")))
    assert merge.main() == []


def test_merge_refuse_une_pr_externe_meme_verte_et_payee(monkeypatch, tmp_path):
    """Défense en profondeur : une PR d'un compte externe n'est jamais fusionnée automatiquement.

    Avec une simple liste noire, une PR externe peut ajouter un fichier (sitecustomize.py,
    conftest.py…) exécuté par le prochain workflow avec les secrets du dépôt.
    """
    import json

    merge = load_merge(monkeypatch)
    seen = tmp_path / "seen.json"
    seen.write_text(json.dumps({"1": {"board": 4, "commission": 300, "commission_status": "verified"}}))
    monkeypatch.setattr(merge, "SEEN_FILE", seen)
    pr = {
        "number": 16,
        "node_id": "PR_16",
        "draft": False,
        "author_association": "NONE",
        "user": {"login": "dev1"},
        "body": "Closes #4 /claim #4",
        "head": {"sha": "abc"},
    }
    runs = {"workflow_runs": [{"name": "tests", "head_sha": "abc", "conclusion": "success", "created_at": "x"}]}

    def fake_get(url, params=None):
        if url.endswith("/pulls"):
            return [pr]
        if url.endswith("/actions/runs"):
            return runs
        raise AssertionError(f"aucun autre appel attendu : {url}")

    monkeypatch.setattr(merge, "gh_get", fake_get)
    monkeypatch.setattr(merge.gh, "post_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("merge")))
    assert merge.main() == []


def test_touches_sensitive_bloque_les_crochets_de_demarrage(monkeypatch):
    merge = load_merge(monkeypatch)
    for name in ("sitecustomize.py", "usercustomize.py", "conftest.py", "pyproject.toml"):
        monkeypatch.setattr(merge, "gh_get", lambda url, params=None, _n=name: [{"filename": _n}])
        assert merge.touches_sensitive(16) is True, name
