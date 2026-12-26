import os
import json
from pathlib import Path
from unittest import mock
import pytest

# ---------------------------------------------------------------------------
# Environment fixture
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def set_env(monkeypatch):
    """Ensure required environment variables are present for all tests.

    The bounty‑board code expects several variables like ``GITHUB_TOKEN`` and
    ``BOARD_REPO``.  We provide deterministic dummy values so that the code can
    run without contacting the real GitHub API.
    """
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "test-owner/test-repo")
    monkeypatch.setenv("CLAIM_TOKEN", "test-claim-token")
    monkeypatch.setenv("PAYMENT_LINK", "https://example.com/pay")
    # The path to the JSON payload that GitHub actions write for the event.
    event_path = Path("tests/fixtures/github_event.json")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_path))
    # Ensure the fixture file exists – it will be written by the test that
    # needs it.  If it already exists we leave it untouched.
    event_path.parent.mkdir(parents=True, exist_ok=True)
    if not event_path.exists():
        event_path.write_text(json.dumps({}))

# ---------------------------------------------------------------------------
# Mock for ``requests`` used inside ``claim.py``
# ---------------------------------------------------------------------------
@pytest.fixture
def mock_requests(monkeypatch):
    """Replace ``requests`` methods with mocks that record calls.

    The claim module imports ``requests`` only to expose it for tests, but the
    actual HTTP calls are performed through the ``gh`` helper.  Nevertheless,
    some code paths import ``requests`` directly, so we provide a lightweight
    mock that mimics ``post`` and ``get`` returning a ``Response``‑like object.
    """
    mock_resp = mock.Mock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_resp.text = ""

    class MockSession:
        def __init__(self):
            self.calls = []

        def post(self, *args, **kwargs):
            self.calls.append(("post", args, kwargs))
            return mock_resp

        def get(self, *args, **kwargs):
            self.calls.append(("get", args, kwargs))
            return mock_resp

    session = MockSession()
    monkeypatch.setattr("claim.requests.post", session.post)
    monkeypatch.setattr("claim.requests.get", session.get)
    return session

# ---------------------------------------------------------------------------
# Fixture for a typical ``/claim`` comment payload
# ---------------------------------------------------------------------------
@pytest.fixture
def claim_event_payload():
    """Return a minimal GitHub issue comment event containing ``/claim``.

    The payload mirrors the structure used by GitHub Actions when a comment is
    created.  Only the fields accessed by ``claim.py`` are included.
    """
    return {
        "action": "created",
        "comment": {
            "body": "/claim #123",
            "user": {"login": "alice"},
        },
        "issue": {
            "number": 42,
            "pull_request": None,
        },
        "repository": {
            "full_name": "test-owner/test-repo",
        },
    }

# ---------------------------------------------------------------------------
# Helper to write the payload to the expected file location
# ---------------------------------------------------------------------------
@pytest.fixture
def write_event_file(tmp_path, claim_event_payload):
    def _write():
        event_path = Path(os.getenv("GITHUB_EVENT_PATH"))
        event_path.write_text(json.dumps(claim_event_payload))
        return event_path
    return _write
