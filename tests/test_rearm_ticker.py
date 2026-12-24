import importlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def load_rearm(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "owner/board")
    import rearm_ticker

    importlib.reload(rearm_ticker)
    return rearm_ticker


def _ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


class FakeGh:
    def __init__(self, runs):
        self.runs = runs
        self.posts = []

    def get_json(self, url, headers, params=None, retries=3):
        return {"workflow_runs": self.runs}

    def post_json(self, url, headers, payload, retries=2):
        self.posts.append((url, payload))
        return type("R", (), {"status_code": 204})()


def test_ticker_alive_when_active(monkeypatch):
    rt = load_rearm(monkeypatch)
    assert rt.ticker_alive([{"status": "queued", "created_at": _ago(120)}]) is True
    assert rt.ticker_alive([{"status": "in_progress", "created_at": _ago(120)}]) is True


def test_ticker_alive_when_fresh(monkeypatch):
    rt = load_rearm(monkeypatch)
    assert rt.ticker_alive([{"status": "completed", "created_at": _ago(3)}]) is True
    assert rt.ticker_alive([{"status": "completed", "created_at": _ago(11)}]) is False
    assert rt.ticker_alive([]) is False


def test_no_dispatch_when_chain_alive(monkeypatch):
    rt = load_rearm(monkeypatch)
    fake = FakeGh([{"status": "completed", "created_at": _ago(2)}])
    monkeypatch.setattr(rt, "gh", fake)
    assert rt.main() is False
    assert fake.posts == []


def test_dispatch_when_chain_dead(monkeypatch):
    rt = load_rearm(monkeypatch)
    fake = FakeGh([{"status": "completed", "created_at": _ago(6 * 24 * 60)}])
    monkeypatch.setattr(rt, "gh", fake)
    assert rt.main() is True
    assert len(fake.posts) == 1
    url, payload = fake.posts[0]
    assert url.endswith("/actions/workflows/ticker.yml/dispatches")
    assert payload == {"ref": "main"}


def test_dispatch_when_no_run_at_all(monkeypatch):
    rt = load_rearm(monkeypatch)
    fake = FakeGh([])
    monkeypatch.setattr(rt, "gh", fake)
    assert rt.main() is True
    assert len(fake.posts) == 1


def test_failure_is_never_fatal(monkeypatch):
    rt = load_rearm(monkeypatch)

    class Boom:
        def get_json(self, *a, **k):
            raise RuntimeError("403")

    monkeypatch.setattr(rt, "gh", Boom())
    assert rt.main() is None
