import json
import os
import unittest
from unittest.mock import patch, MagicMock

# Ensure the module can find the claim script relative to project root
import sys
sys.path.append(os.path.abspath('.'))

import claim

class TestClaimLogic(unittest.TestCase):
    def setUp(self):
        # Prepare a base event structure
        self.base_event = {
            "issue": {
                "number": 123,
                "labels": [{"name": "bounty"}],
                "assignee": None,
            },
            "comment": {
                "body": "/claim",
                "user": {"login": "testuser"},
            },
        }
        # Write the event to a temporary file path expected by claim.py
        self.event_path = "temp_event.json"
        os.environ["GITHUB_EVENT_PATH"] = self.event_path
        with open(self.event_path, "w", encoding="utf-8") as f:
            json.dump(self.base_event, f)
        # Mock environment variables required by claim.py
        os.environ["GITHUB_TOKEN"] = "dummy-token"
        os.environ["BOARD_REPO"] = "owner/repo"
        os.environ["PAYMENT_LINK"] = "https://pay.example.com"

    def tearDown(self):
        if os.path.exists(self.event_path):
            os.remove(self.event_path)
        # Clean up env vars
        for var in ["GITHUB_EVENT_PATH", "GITHUB_TOKEN", "BOARD_REPO", "PAYMENT_LINK"]:
            os.environ.pop(var, None)

    @patch('requests.post')
    def test_successful_claim_assigns_user_and_labels(self, mock_post):
        # Mock successful POST responses (GitHub returns 200 OK)
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response

        # Run main logic
        claim.main()

        # Expect three POST calls: assignees, labels, comment (payment link)
        self.assertEqual(mock_post.call_count, 3)
        calls = [c[0][0] for c in mock_post.call_args_list]
        self.assertIn(f"{claim.API}/repos/{claim.BOARD_REPO}/issues/123/assignees", calls)
        self.assertIn(f"{claim.API}/repos/{claim.BOARD_REPO}/issues/123/labels", calls)
        self.assertIn(f"{claim.API}/repos/{claim.BOARD_REPO}/issues/123/comments", calls)

        # Verify payloads contain correct data
        assignee_payload = mock_post.call_args_list[0][1]['json']
        self.assertEqual(assignee_payload, {"assignees": ["testuser"]})
        label_payload = mock_post.call_args_list[1][1]['json']
        self.assertIn("claimed", label_payload["labels"])
        comment_body = mock_post.call_args_list[2][1]['json']['body']
        self.assertIn("✅ Claim enregistré", comment_body)
        self.assertIn("https://pay.example.com", comment_body)

    @patch('requests.post')
    def test_claim_already_claimed_returns_warning(self, mock_post):
        # Modify event to simulate already claimed issue
        event = self.base_event.copy()
        event["issue"]["labels"].append({"name": "claimed"})
        event["issue"]["assignee"] = {"login": "otheruser"}
        with open(self.event_path, "w", encoding="utf-8") as f:
            json.dump(event, f)

        claim.main()

        # Only one comment should be posted warning about existing claim
        mock_post.assert_called_once()
        url = mock_post.call_args[0][0]
        self.assertTrue(url.endswith(f"/issues/123/comments"))
        body = mock_post.call_args[1]['json']['body']
        self.assertIn("Déjà réclamée", body)
        self.assertIn("otheruser", body)

    @patch('requests.post')
    def test_non_bounty_label_ignored(self, mock_post):
        # Issue without 'bounty' label should result in no action
        event = self.base_event.copy()
        event["issue"]["labels"] = []
        with open(self.event_path, "w", encoding="utf-8") as f:
            json.dump(event, f)

        claim.main()
        mock_post.assert_not_called()

    @patch('requests.post')
    def test_comment_not_starting_with_claim_ignored(self, mock_post):
        # Comment body not starting with /claim should be ignored
        event = self.base_event.copy()
        event["comment"]["body"] = "Nice work!"
        with open(self.event_path, "w", encoding="utf-8") as f:
            json.dump(event, f)

        claim.main()
        mock_post.assert_not_called()

    @patch('requests.post')
    def test_missing_payment_link_uses_default_message(self, mock_post):
        # Remove PAYMENT_LINK env var to test fallback message
        os.environ.pop("PAYMENT_LINK", None)
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response

        claim.main()
        # Verify comment contains fallback text (no link)
        comment_body = mock_post.call_args_list[2][1]['json']['body']
        self.assertIn("✅ Claim enregistré", comment_body)
        self.assertNotIn("https://", comment_body)

if __name__ == '__main__':
    unittest.main()
