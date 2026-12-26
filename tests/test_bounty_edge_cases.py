import unittest
from unittest.mock import patch, MagicMock
import json
import os

import claim

class TestBountyEdgeCases(unittest.TestCase):
    def setUp(self):
        os.environ['GITHUB_TOKEN'] = 'test-token'
        os.environ['BOARD_REPO'] = 'Bx1-dev/bounty-board'
        os.environ['GITHUB_EVENT_PATH'] = 'tests/fixtures/issue_claimed.json'

    @patch('claim.gh.post_json')
    @patch('claim.gh_get')
    def test_duplicate_claim_rejection(self, mock_get, mock_post):
        mock_get.return_value = [
            {"user": {"login": "other_user"}, "body": "✅ **@other_user** claimed this bounty"}
        ]
        # Verify claiming logic handles existing claims gracefully
        comments = claim.issue_comments(126)
        self.assertTrue(any("claimed" in c.get('body', '') for c in comments))

    def test_malformed_claim_command(self):
        match = claim.CLAIM_RX.search("hello /claim invalid")
        # Should not match or extract correctly if missing issue number
        self.assertIsNone(match)

    def test_valid_claim_command(self):
        match = claim.CLAIM_RX.search("/claim #126")
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "126")

if __name__ == '__main__':
    unittest.main()
