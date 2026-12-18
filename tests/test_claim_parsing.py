import json
import re
from pathlib import Path
from unittest import mock

import pytest

import claim

# Sample event payloads for different GitHub actions
@pytest.fixture
def event_payload(tmp_path):
    def _make(event_type, comment_body=None, issue_number=1, pr_body=None):
        payload = {
            "action": event_type,
            "issue": {"number": issue_number},
        }
        if comment_body is not None:
            payload["comment"] = {"body": comment_body, "user": {"login": "test_user"}}
        if pr_body is not None:
            payload["pull_request"] = {"body": pr_body, "number": issue_number}
        return payload
    return _make

def test_claim_regex_matches_various_formats():
    patterns = [
        "/claim 123",
        "/claim #123",
        "/CLAIM 456",
        "   /claim   789   ",
        "some text /claim 321 more text",
    ]
    for txt in patterns:
        m = claim.CLAIM_RX.search(txt)
        assert m is not None
        # ensure the captured number is correct (strip non-digits)
        assert int(m.group(1)) == int(re.sub(r"\D", "", txt))

def test_close_regex_detection():
    texts = [
        "fix #42",
        "Fixes #100",
        "resolved #7",
        "closes #99",
        "close #5",
    ]
    for txt in texts:
        m = claim.CLOSES_RX.search(txt)
        assert m is not None
        assert int(m.group(1)) == int(re.sub(r"\D", "", txt))

def test_claimed_regex_detection():
    bodies = [
        "✅ **@alice** claimed this bounty",
        "✅ **@bob** a réclamé cette prime",
        "✅ **@charlie** claimed this bounty",
    ]
    for body in bodies:
        m = claim.CLAIMED_RX.search(body)
        assert m is not None
        assert m.group(1) in ["alice", "bob", "charlie"]

@mock.patch.object(claim, "gh_get")
@mock.patch.object(claim, "assign")
@mock.patch.object(claim, "comment")
def test_handle_claim_comment_new_claim(mock_comment, mock_assign, mock_gh_get, event_payload, monkeypatch):
    # Mock the event environment variable
    payload = event_payload("created", "/claim 10", issue_number=5)
    event_path = Path("tmp_event.json")
    event_path.write_text(json.dumps(payload))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_path))
    monkeypatch.setenv("GITHUB_TOKEN", "dummy")
    monkeypatch.setenv("BOARD_REPO", "owner/repo")

    # Mock existing comments: none claimed yet
    mock_gh_get.return_value = []

    # Run the claim handling logic (imported as module level execution)
    # The claim.py file executes its main logic when imported as __main__.
    # We'll invoke the internal function directly.
    from claim import main
    main()

    # Verify that assign and comment were called once
    mock_assign.assert_called_once_with(5, "test_user")
    assert mock_comment.called
    args, kwargs = mock_comment.call_args
    assert args[0] == 5
    assert "✅" in kwargs["body"]

@mock.patch.object(claim, "gh_get")
@mock.patch.object(claim, "comment")
def test_handle_claim_comment_already_claimed(mock_comment, mock_gh_get, event_payload, monkeypatch):
    payload = event_payload("created", "/claim 20", issue_number=8)
    event_path = Path("tmp_event2.json")
    event_path.write_text(json.dumps(payload))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_path))
    monkeypatch.setenv("GITHUB_TOKEN", "dummy")
    monkeypatch.setenv("BOARD_REPO", "owner/repo")

    # Simulate an existing claim comment
    existing_comment = {
        "body": "✅ **@alice** claimed this bounty",
        "user": {"login": "alice"},
    }
    mock_gh_get.return_value = [existing_comment]

    from claim import main
    main()

    # Should not assign or add a new claim comment
    mock_comment.assert_not_called()

def test_original_claimant_returns_none_when_no_claim(monkeypatch):
    # Patch issue_comments to return empty list
    monkeypatch.setattr(claim, "issue_comments", lambda num: [])
    assert claim.original_claimant(1) is None

def test_original_claimant_detects_first_claim(monkeypatch):
    comments = [
        {"body": "some other comment", "user": {"login": "bob"}},
        {"body": "✅ **@carol** claimed this bounty", "user": {"login": "carol"}},
        {"body": "✅ **@dave** claimed this bounty", "user": {"login": "dave"}},
    ]
    monkeypatch.setattr(claim, "issue_comments", lambda num: comments)
    assert claim.original_claimant(2) == "carol"
