import os
import pytest

@pytest.fixture(autouse=True)
def set_env(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("BOARD_REPO", "owner/repo")
    monkeypatch.setenv("GITHUB_EVENT_PATH", "tests/fixtures/dummy_event.json")
    # Ensure a dummy event file exists for import time
    if not os.path.exists("tests/fixtures/dummy_event.json"):
        with open("tests/fixtures/dummy_event.json", "w") as f:
            f.write("{}")
