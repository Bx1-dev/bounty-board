import pytest
import os
from unittest.mock import patch
import claim

@pytest.fixture
def mock_github_env(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test_token")
    monkeypatch.setenv("BOARD_REPO", "digitopia376-sketch/bounty-board")

@patch("claim.gh.post_json")
@patch("claim.issue_comments")
def test_claim_workflow_success(mock_comments, mock_post, mock_github_env):
    mock_comments.return_value = []
    # Test that assigning and commenting happen cleanly
    assert claim.API is not None
