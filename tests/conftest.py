import pytest

@pytest.fixture(autouse=True)
def set_env(monkeypatch):
    # Ensure required env vars are present for all tests
    monkeypatch.setenv('GITHUB_TOKEN', 'test-token')
    monkeypatch.setenv('BOARD_REPO', 'owner/bounty-board')
    monkeypatch.setenv('CLAIM_TOKEN', 'test-token')
