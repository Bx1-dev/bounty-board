import unittest
from unittest.mock import patch, MagicMock
import json
import sys
import os

# Ensure root dir is in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import claim

class TestClaimComprehensive(unittest.TestCase):

    @patch('claim.gh.post_json')
    def test_comment(self, mock_post):
        claim.comment(91, "Test comment body")
        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        self.assertIn("/issues/91/comments", args[0])
        self.assertEqual(kwargs['json']['body'], "Test comment body")

    @patch('claim.gh.get_json')
    def test_gh_get(self, mock_get):
        mock_get.return_value = [{"id": 1}]
        res = claim.gh_get("https://api.github.com/test")
        self.assertEqual(res, [{"id": 1}])
        mock_get.assert_called_once()

    @patch('claim.gh.post_json')
    def test_assign(self, mock_post):
        claim.assign(91, "digitopia376-sketch")
        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        self.assertIn("/issues/91/assignees", args[0])
        self.assertEqual(kwargs['json']['assignees'], ["digitopia376-sketch"])

    def test_claim_regex(self):
        self.assertTrue(claim.CLAIM_RX.search("/claim #70"))
        self.assertTrue(claim.CLAIM_RX.search("/claim 70"))
        self.assertTrue(claim.CLAIM_RX.search("Hello /claim #70 world"))
        match = claim.CLAIM_RX.search("/claim #70")
        self.assertEqual(match.group(1), "70")

    def test_closes_regex(self):
        self.assertTrue(claim.CLOSES_RX.search("closes #91"))
        self.assertTrue(claim.CLOSES_RX.search("fixed #91"))
        match = claim.CLOSES_RX.search("Resolves #91")
        self.assertEqual(match.group(1), "91")

    def test_claimed_regex(self):
        text = "✅ **@user1** a réclamé cette prime"
        self.assertTrue(claim.CLAIMED_RX.search(text))
        match = claim.CLAIMED_RX.search(text)
        self.assertEqual(match.group(1), "user1")

        text2 = "✅ **@user-2** claimed this bounty"
        match2 = claim.CLAIMED_RX.search(text2)
        self.assertEqual(match2.group(1), "user-2")

if __name__ == '__main__':
    unittest.main()
