import unittest
import time
from unittest.mock import patch, MagicMock
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import claim


class TestClaimSecurity(unittest.TestCase):
    """Test security features of claim endpoint."""
    
    def setUp(self):
        """Set up test environment."""
        # Reset rate limit store
        claim.rate_limit_store.clear()
    
    def test_rate_limiting(self):
        """Test that rate limiting works correctly."""
        user = "testuser"
        
        # Should allow first 5 requests
        for i in range(claim.RATE_LIMIT_MAX_REQUESTS):
            self.assertTrue(claim.check_rate_limit(user))
        
        # 6th request should be blocked
        self.assertFalse(claim.check_rate_limit(user))
    
    def test_rate_limit_window(self):
        """Test that rate limit window expires correctly."""
        user = "testuser"
        
        # Fill up the rate limit
        for i in range(claim.RATE_LIMIT_MAX_REQUESTS):
            claim.check_rate_limit(user)
        
        # Should be blocked
        self.assertFalse(claim.check_rate_limit(user))
        
        # Simulate time passing beyond window
        with patch('time.time', return_value=time.time() + claim.RATE_LIMIT_WINDOW + 1):
            self.assertTrue(claim.check_rate_limit(user))
    
    def test_validate_issue_number_valid(self):
        """Test valid issue numbers."""
        self.assertTrue(claim.validate_issue_number("123"))
        self.assertTrue(claim.validate_issue_number("1"))
        self.assertTrue(claim.validate_issue_number("999999"))
    
    def test_validate_issue_number_invalid(self):
        """Test invalid issue numbers."""
        self.assertFalse(claim.validate_issue_number(""))
        self.assertFalse(claim.validate_issue_number("abc"))
        self.assertFalse(claim.validate_issue_number("123abc"))
        self.assertFalse(claim.validate_issue_number("-123"))
        self.assertFalse(claim.validate_issue_number("123.45"))
        self.assertFalse(claim.validate_issue_number("1" * 11))  # Too long
    
    def test_claim_issue_rate_limited(self):
        """Test that claim_issue respects rate limiting."""
        user = "testuser"
        issue = {
            "number": 123,
            "labels": [{"name": "bounty"}],
            "assignee": None
        }
        
        # Fill up rate limit
        for i in range(claim.RATE_LIMIT_MAX_REQUESTS):
            claim.check_rate_limit(user)
        
        with patch('claim.comment') as mock_comment:
            claim.claim_issue(issue, user)
            mock_comment.assert_called_once()
            call_args = mock_call_args = mock_comment.call_args[0]
            self.assertIn("Rate limit exceeded", call_args[1])
    
    def test_claim_issue_invalid_issue_number(self):
        """Test that claim_issue validates issue number."""
        user = "testuser"
        issue = {
            "number": "invalid",
            "labels": [{"name": "bounty"}],
            "assignee": None
        }
        
        with patch('claim.comment') as mock_comment:
            claim.claim_issue(issue, user)
            mock_comment.assert_called_once()
            call_args = mock_comment.call_args[0]
            self.assertIn("Invalid issue number", call_args[1])
    
    def test_claim_issue_already_claimed(self):
        """Test that claim_issue handles already claimed issues."""
        user = "testuser"
        issue = {
            "number": 123,
            "labels": [{"name": "bounty"}, {"name": "claimed"}],
            "assignee": {"login": "otheruser"}
        }
        
        with patch('claim.comment') as mock_comment:
            claim.claim_issue(issue, user)
            mock_comment.assert_called_once()
            call_args = mock_comment.call_args[0]
            self.assertIn("already claimed", call_args[1])
    
    def test_claim_issue_idempotent(self):
        """Test that claim_issue is idempotent for same user."""
        user = "testuser"
        issue = {
            "number": 123,
            "labels": [{"name": "bounty"}, {"name": "claimed"}],
            "assignee": {"login": "testuser"}
        }
        
        with patch('claim.comment') as mock_comment:
            claim.claim_issue(issue, user)
            mock_comment.assert_not_called()


if __name__ == "__main__":
    unittest.main()
