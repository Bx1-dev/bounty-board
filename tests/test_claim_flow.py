import json
import os
from unittest import mock

import pytest

from claim import claim_issue, payment_evidence, comment, gh_get

# Load fixtures
def load_json(name):
    path = os.path.join(os.path.dirname(__file__), "fixtures", f"{name}.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

@pytest.fixture
def issue_bounty():
    return load_json("issue_bounty")

@pytest.fixture
def issue_claimed():
    return load_json("issue_claimed")

@pytest.fixture
def comments_payment():
    return load_json("comments_payment")

def test_successful_claim(monkeypatch, issue_bounty):
    # Mock GET to return the issue payload
    def mock_get(url, headers=None, params=None, timeout=None):
        if url.endswith(f"/issues/{issue_bounty['number']}"):
            return mock.Mock(status_code=200, json=lambda: issue_bounty)
        raise RuntimeError("Unexpected GET URL")
    monkeypatch.setattr("requests.get", mock_get)

    # Mock POST for comment creation
    posted = {}
    def mock_post(url, headers=None, json=None, timeout=None):
        posted["body"] = json.get("body")
        return mock.Mock(status_code=201, json=lambda: {"id": 42, "body": json["body"]})
    monkeypatch.setattr("requests.post", mock_post)

    # Execute claim
    claim_issue(issue_bounty, user="bob")

    # Verify that a comment was posted containing the commission notice
    assert "commission" in posted["body"].lower()

def test_idempotent_claim(monkeypatch, issue_claimed):
    # Issue already claimed by alice; bob attempts claim – should be ignored
    def mock_get(url, headers=None, params=None, timeout=None):
        if url.endswith(f"/issues/{issue_claimed['number']}"):
            return mock.Mock(status_code=200, json=lambda: issue_claimed)
        raise RuntimeError("Unexpected GET URL")
    monkeypatch.setattr("requests.get", mock_get)

    # Spy on comment to ensure no new comment is posted
    mock_post = mock.Mock()
    monkeypatch.setattr("requests.post", mock_post)

    claim_issue(issue_claimed, user="bob")
    mock_post.assert_not_called()

def test_claim_non_bounty(monkeypatch):
    non_bounty_issue = {"number": 200, "labels": [], "assignee": None}
    def mock_get(url, headers=None, params=None, timeout=None):
        return mock.Mock(status_code=200, json=lambda: non_bounty_issue)
    monkeypatch.setattr("requests.get", mock_get)
    mock_post = mock.Mock()
    monkeypatch.setattr("requests.post", mock_post)

    claim_issue(non_bounty_issue, user="charlie")
    mock_post.assert_not_called()

def test_payment_evidence_detection(monkeypatch, comments_payment):
    # Mock GET to return comments containing payment evidence
    def mock_get(url, headers=None, params=None, timeout=None):
        if url.endswith("/comments"):
            return mock.Mock(status_code=200, json=lambda: comments_payment)
        raise RuntimeError("Unexpected GET URL")
    monkeypatch.setattr("requests.get", mock_get)

    evidence = payment_evidence(comments_payment)
    assert evidence is not None
    assert "0xABCDEF" in evidence
