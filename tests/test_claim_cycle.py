import json
import os
from pathlib import Path
from unittest import mock

import pytest
import requests

# Import the module under test
from claim import main as claim_main


# Helper to build a minimal GitHub event payload
def make_event(issue_labels, assignee=None, comment_body="/claim", user_login="test_user"):
    issue = {
        "number": 123,
        "labels": [{"name": name} for name in issue_labels],
        "assignee": {"login": assignee} if assignee else None,
    }
    event = {
        "issue": issue,
        "comment": {"body": comment_body, "user": {"login": user_login}},
    }
    return event

# Fixture to set required environment variables for claim.py
@pytest.fixture(autouse=True)
def set_env(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")
    monkeypatch.setenv("BOARD_REPO", "owner/repo")
    # Create a temporary file that will act as GITHUB_EVENT_PATH
    event_path = tmp_path / "event.json"
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_path))
    return event_path

# Mock for requests.post that records calls
class RequestsPostMock:
    def __init__(self):
        self.calls = []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json})
        # Simulate a successful GitHub response
        response = mock.Mock()
        response.status_code = 200
        response.json.return_value = {}
        return response

@pytest.fixture
def post_mock(monkeypatch):
    mocker = RequestsPostMock()
    monkeypatch.setattr(requests, "post", mocker)
    return mocker

def test_successful_claim(set_env, post_mock):
    # Prepare event payload for an unclaimed bounty issue
    event = make_event(issue_labels=["bounty"])
    Path(os.environ["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))

    claim_main()

    # Verify that the assignee request was made
    assignee_url = f"https://api.github.com/repos/{os.environ['BOARD_REPO']}/issues/123/assignees"
    label_url = f"https://api.github.com/repos/{os.environ['BOARD_REPO']}/issues/123/labels"
    comment_url = f"https://api.github.com/repos/{os.environ['BOARD_REPO']}/issues/123/comments"

    # Find the three expected calls
    urls = [c["url"] for c in post_mock.calls]
    assert assignee_url in urls, "Assignee API not called"
    assert label_url in urls, "Label API not called"
    assert comment_url in urls, "Comment API not called"

    # Verify payloads
    assignee_call = next(c for c in post_mock.calls if c["url"] == assignee_url)
    assert assignee_call["json"] == {"assignees": ["test_user"]}

    label_call = next(c for c in post_mock.calls if c["url"] == label_url)
    # The script adds both "claimed" and a payment link label if PAYMENT_LINK is set
    expected_labels = ["claimed"]
    if os.getenv("PAYMENT_LINK"):
        expected_labels.append(os.getenv("PAYMENT_LINK"))
    assert set(label_call["json"]["labels"]) == set(expected_labels)

    comment_call = next(c for c in post_mock.calls if c["url"] == comment_url)
    # No comment should be posted on a successful claim (only on errors)
    assert "Déjà réclamée" not in comment_call["json"]["body"]

def test_already_claimed(set_env, post_mock):
    # Issue already has the 'claimed' label and an assignee
    event = make_event(issue_labels=["bounty", "claimed"], assignee="other_user")
    Path(os.environ["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))

    claim_main()

    # Only a comment should be posted, no assignee or label changes
    comment_url = f"https://api.github.com/repos/{os.environ['BOARD_REPO']}/issues/123/comments"
    assert any(c["url"] == comment_url for c in post_mock.calls), "Comment not posted for already claimed issue"
    # Ensure no assignee or label POSTs were made
    assignee_url = f"https://api.github.com/repos/{os.environ['BOARD_REPO']}/issues/123/assignees"
    label_url = f"https://api.github.com/repos/{os.environ['BOARD_REPO']}/issues/123/labels"
    assert not any(c["url"] == assignee_url for c in post_mock.calls), "Assignee should not be changed"
    assert not any(c["url"] == label_url for c in post_mock.calls), "Labels should not be changed"

    # Verify the comment body mentions the existing assignee
    comment_call = next(c for c in post_mock.calls if c["url"] == comment_url)
    assert "Déjà réclamée" in comment_call["json"]["body"]
    assert "other_user" in comment_call["json"]["body"]

def test_non_claim_comment_ignored(set_env, post_mock):
    # Issue with bounty label but comment does not start with /claim
    event = make_event(issue_labels=["bounty"], comment_body="looks good")
    Path(os.environ["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))

    claim_main()

    # No API calls should be made because the comment is irrelevant
    assert post_mock.calls == []

def test_missing_bounty_label(set_env, post_mock):
    # Issue without the required 'bounty' label
    event = make_event(issue_labels=[])
    Path(os.environ["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))

    claim_main()

    # The script should silently ignore the issue
    assert post_mock.calls == []
