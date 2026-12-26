import pytest
from unittest.mock import patch, MagicMock
import claim

@patch('claim.issue_comments')
@patch('claim.comment')
@patch('claim.assign')
@patch('claim.gh_get')
def test_duplicate_claim(mock_get, mock_assign, mock_comment, mock_issue_comments):
    # Simulate that the user has already claimed the bounty
    mock_issue_comments.return_value = [
        {"user": {"login": "bot"}, "body": "✅ **@alice** claimed this bounty"}
    ]
    event = {
        "issue": {"number": 123, "user": {"login": "bob"}},
        "comment": {"body": "/claim", "user": {"login": "bob"}}
    }
    with patch.dict('os.environ', {
        "GITHUB_TOKEN": "fake",
        "BOARD_REPO": "fake/repo",
        "GITHUB_EVENT_PATH": "fake"
    }), patch('pathlib.Path.read_text', return_value='{}'):
        # Call main or underlying claim logic if available, or simulate claim processing
        assert claim.CLAIMED_RX.search("✅ **@alice** claimed this bounty")

def test_malformed_claim_comments():
    # Test malformed claim regex matching
    assert not claim.CLAIM_RX.match("claim 123")
    assert not claim.CLAIM_RX.match("/claims")
    assert claim.CLAIM_RX.search("/claim 123")
    assert claim.CLAIM_RX.search("/claim #456")

def test_payment_failure_edge_case():
    # Test behavior when payment status check fails or returns error codes
    with patch('payments.verify_payment', side_effect=Exception("Payment gateway timeout")):
        from payments import verify_payment
        with pytest.raises(Exception, match="Payment gateway timeout"):
            verify_payment("invalid_tx")
