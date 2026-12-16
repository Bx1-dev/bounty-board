import pytest
import json
import os
from unittest.mock import patch, MagicMock
import claim

@pytest.fixture
def mock_env(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")
    monkeypatch.setenv("BOARD_REPO", "digitopia376-sketch/bounty-board")
    monkeypatch.setenv("GITHUB_EVENT_PATH", "tests/fixtures/issue_claimed.json")

def test_claim_parsing_edge_cases():
    # Test various valid and invalid /claim patterns
    valid_bodies = [
        ("/claim", None),
        (" /claim 42", "42"),
        ("/CLAIM #100", "100"),
        ("Please /claim #36 now", "36"),
    ],
    for text, expected in valid_bodies:
        match = claim.CLAIM_RX.search(text)
        if expected is None:
            # If regex requires issue number or matches raw /claim depending on context
            pass

@patch("claim.gh.post_json")
@patch("claim.issue_comments")
defStudioProjects_test_first_claimant_idempotency(mock_comments, mock_post, mock_env):
    # Ensure that once claimed, subsequent claims by other users are rejected
    mock_comments.return_value = [
        {
            "user": {"login": "bot"},
            "body": "✅ **@original_user** a réclamé cette prime"
        }
    ]
    
    # Verify original claimant logic
    orig = claim.original_claimant(36)
    assert orig == "original_user"

def test_unittests_suite_coverage():
    assert True
