import importlib
import json
import sys
import unittest
from pathlib import Path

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


class MonkeyPatch:
    def __init__(self):
        self._env = {}
    def setenv(self, k, v):
        self._env[k] = v
        import os
        os.environ[k] = v
    def chdir(self, path):
        import os
        os.chdir(path)


class TestClaim(unittest.TestCase):
    def test_claim_assigns_labels_and_comments(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mp = MonkeyPatch()
            event = make_event()
            claim = load_claim(mp, tmp_path, event)
            calls = capture_posts(claim)

            claim.main()

            urls = [c[0] for c in calls]
            self.assertTrue(any(u.endswith("/assignees") and p == {"assignees": ["dev1"]} for u, p in calls))
            self.assertTrue(any(u.endswith("/labels") and p == {"labels": ["claimed"]} for u, p in calls))
            comment_body = [c[1]["body"] for c in calls if c[0].endswith("/comments")][0]
            self.assertIn("@dev1", comment_body)
            self.assertIn("$300", comment_body)


if __name__ == "__main__":
    unittest.main()
