import json
import builtins
from unittest import mock

import pytest

import claim

# Helper to build a minimal GitHub event payload
def make_event(body, user="testuser"):
    return {
        "comment": {"body": body, "user": {"login": user}},
        "issue": {"number": 42},
    }

def test_sanitize_comment_escapes_html():
    raw = "<script>alert('xss')</script>"
    safe = claim._sanitize_comment_body(raw)
    assert "&lt;script&gt;" in safe and "&lt;/script&gt;" in safe

def test_sanitize_comment_strips_control_chars():
    raw = "Hello\x01\x02World"
    safe = claim._sanitize_comment_body(raw)
    assert "\x01" not in safe and "\x02" not in safe

def test_extract_claim_number_valid():
    assert claim._extract_claim_number("/claim #123") == 123
    assert claim._extract_claim_number("please /claim 456 now") == 456

def test_extract_claim_number_invalid():
    assert claim._extract_claim_number("no command here") is None
    assert claim._extract_claim_number("/claim notanumber") is None

@mock.patch.object(claim, "gh_get")
@mock.patch.object(claim, "assign")
@mock.patch.object(claim, "comment")
def test_handle_claim_success(mock_comment, mock_assign, mock_gh_get):
    # Mock issue response with a label indicating a bounty
    mock_gh_get.return_value = {"labels": [{"name": "bounty"}]}
    event = make_event("/claim #99", user="alice")
    claim.handle_claim(event)
    mock_assign.assert_called_once_with(99, "alice")
    # Ensure a confirmation comment is posted on the target issue
    mock_comment.assert_any_call(99, mock.ANY)

@mock.patch.object(claim, "comment")
def test_handle_claim_non_bot_user_rejection(mock_comment):
    event = make_event("/claim #1", user="github-actions[bot]")
    claim.handle_claim(event)
    mock_comment.assert_called_once()
    args, _ = mock_comment.call_args
    assert args[0] == 42  # original issue number
    assert "Bots cannot claim" in args[1]

@mock.patch.object(claim, "comment")
def test_handle_claim_missing_fields():
    with pytest.raises(ValueError):
        claim.handle_claim({})

@mock.patch.object(claim, "comment")
def test_handle_claim_no_label(mock_comment, monkeypatch):
    # Simulate an issue without labels (not a bounty)
    with mock.patch.object(claim, "gh_get", return_value={"labels": []}):
        event = make_event("/claim #5")
        claim.handle_claim(event)
    mock_comment.assert_called_once()
    args, _ = mock_comment.call_args
    assert "not found or has no labels" in args[1]
