import importlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def load_nf(monkeypatch, **env):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "owner/board")
    monkeypatch.setenv("WORKFLOW_FILE", "bounty.yml")
    monkeypatch.setenv("GITHUB_RUN_ID", "900")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    import notify_failure

    importlib.reload(notify_failure)
    return notify_failure


def _ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


def _run(run_id, conclusion, minutes_ago):
    return {"id": run_id, "conclusion": conclusion, "created_at": _ago(minutes_ago)}


class FakeGh:
    def __init__(self, runs):
        self.runs = runs

    def get_json(self, url, headers, params=None, retries=3):
        return {"workflow_runs": self.runs}


class FakeResp:
    status_code = 200


def test_first_failure_of_burst_alerts(monkeypatch):
    nf = load_nf(monkeypatch)
    runs = [_run(900, "failure", 0), _run(899, "success", 3)]
    assert nf.should_alert(runs, 900) is True


def test_second_failure_within_window_is_silenced(monkeypatch):
    nf = load_nf(monkeypatch)
    runs = [_run(900, "failure", 0), _run(899, "failure", 5)]
    assert nf.should_alert(runs, 900) is False


def test_failure_older_than_window_alerts_again(monkeypatch):
    nf = load_nf(monkeypatch)
    runs = [_run(900, "failure", 0), _run(899, "failure", 75)]
    assert nf.should_alert(runs, 900) is True


def test_unknown_current_run_fails_open(monkeypatch):
    nf = load_nf(monkeypatch)
    assert nf.should_alert([_run(899, "failure", 1)], 900) is True


def test_main_sends_one_alert_on_first_failure(monkeypatch):
    nf = load_nf(monkeypatch)
    monkeypatch.setattr(nf, "gh", FakeGh([_run(900, "failure", 0), _run(899, "success", 3)]))
    sent = []
    monkeypatch.setattr(nf.requests, "post", lambda url, json=None, timeout=None: sent.append(json) or FakeResp())
    assert nf.main() is True
    assert len(sent) == 1
    assert "run failed" in sent[0]["text"]
    assert "actions/runs/900" in sent[0]["text"]


def test_main_silences_burst(monkeypatch):
    nf = load_nf(monkeypatch)
    monkeypatch.setattr(nf, "gh", FakeGh([_run(900, "failure", 0), _run(899, "failure", 4)]))
    sent = []
    monkeypatch.setattr(nf.requests, "post", lambda url, json=None, timeout=None: sent.append(json) or FakeResp())
    assert nf.main() is False
    assert sent == []


def test_main_without_telegram_is_noop(monkeypatch):
    nf = load_nf(monkeypatch, TELEGRAM_CHAT_ID="")
    called = []
    monkeypatch.setattr(nf.requests, "post", lambda *a, **k: called.append(a))
    assert nf.main() is False
    assert called == []
