import importlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_watchdog(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "owner/board")
    import watchdog

    importlib.reload(watchdog)
    return watchdog


def _runs(minutes_ago):
    created = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")
    return {"workflow_runs": [{"conclusion": "success", "created_at": created}]}


def test_watchdog_ok_when_recent(monkeypatch):
    wd = load_watchdog(monkeypatch)
    monkeypatch.setattr(wd, "gh", type("G", (), {"get_json": staticmethod(lambda *a, **k: _runs(10))})())
    posted = []
    monkeypatch.setattr(wd.requests, "post", lambda *a, **k: posted.append(a))
    assert wd.main() is False
    assert posted == []


def test_watchdog_alerts_when_stale(monkeypatch):
    wd = load_watchdog(monkeypatch)
    monkeypatch.setattr(wd, "gh", type("G", (), {"get_json": staticmethod(lambda *a, **k: _runs(90))})())
    monkeypatch.setattr(wd, "TELEGRAM_TOKEN", "123:abc")
    monkeypatch.setattr(wd, "TELEGRAM_CHAT_ID", "42")
    posted = []
    monkeypatch.setattr(wd.requests, "post", lambda url, json=None, timeout=None: posted.append(json))
    assert wd.main() is True
    assert "no successful scan" in posted[0]["text"]


def test_watchdog_survives_api_error(monkeypatch):
    wd = load_watchdog(monkeypatch)
    monkeypatch.setattr(wd.time, "sleep", lambda s: None)

    def boom(*a, **k):
        raise wd.requests.HTTPError("404 Not Found")

    monkeypatch.setattr(wd, "gh", type("G", (), {"get_json": staticmethod(boom)})())
    assert wd.main() is False
