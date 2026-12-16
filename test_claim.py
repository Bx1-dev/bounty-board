import unittest
import json
import os
from unittest.mock import patch, MagicMock
import claim

class TestClaim(unittest.TestCase):
    def setUp(self):
        self.event = {
            "issue": {
                "number": 1,
                "labels": [{"name": "bounty"}],
                "locked": False,
                "assignee": None
            },
            "comment": {
                "body": "/claim",
                "user": {"login": "testuser"}
            }
        }
        
    @patch('claim.EVENT', new_callable=lambda: self.event)
    @patch('claim.comment')
    @patch('claim.requests.post')
    def test_successful_claim(self, mock_post, mock_comment):
        mock_post.return_value = MagicMock(status_code=200)
        mock_post.return_value.raise_for_status = MagicMock()
        claim.main()
        self.assertEqual(mock_post.call_count, 2)  # Assign and label
        self.assertEqual(mock_comment.call_count, 1)
        self.assertIn("Réclamée par @testuser", mock_comment.call_args[0][1])

    @patch('claim.EVENT', new_callable=lambda: self.event)
    @patch('claim.comment')
    @patch('claim.requests.post')
    def test_already_claimed(self, mock_post, mock_comment):
        self.event["issue"]["labels"].append({"name": "claimed"})
        self.event["issue"]["assignee"] = {"login": "otheruser"}
        claim.main()
        self.assertEqual(mock_post.call_count, 0)
        self.assertEqual(mock_comment.call_count, 1)
        self.assertIn("Déjà réclamée par @otheruser", mock_comment.call_args[0][1])

    @patch('claim.EVENT', new_callable=lambda: self.event)
    @patch('claim.comment')
    @patch('claim.requests.post')
    def test_rate_limited(self, mock_post, mock_comment):
        claim._rate_limit_cache["testuser"] = claim.time.time()
        claim.main()
        self.assertEqual(mock_post.call_count, 0)
        self.assertEqual(mock_comment.call_count, 1)
        self.assertIn("Trop de tentatives", mock_comment.call_args[0][1])

    @patch('claim.EVENT', new_callable=lambda: self.event)
    @patch('claim.comment')
    @patch('claim.requests.post')
    def test_invalid_command(self, mock_post, mock_comment):
        self.event["comment"]["body"] = "/invalid"
        claim.main()
        self.assertEqual(mock_post.call_count, 0)
        self.assertEqual(mock_comment.call_count, 0)

if __name__ == "__main__":
    unittest.main()
