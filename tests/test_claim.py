import unittest
from unittest.mock import patch, MagicMock
import claim

class TestClaimModule(unittest.TestCase):
    @patch('claim.gh.post_json')
    def test_comment(self, mock_post):
        claim.BOARD_REPO = "test/repo"
        claim.comment(1, "Hello World")
        mock_post.assert_called_once()

    def test_claim_rx(self):
        match = claim.CLAIM_RX.search("/claim #91")
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "91")

if __name__ == '__main__':
    unittest.main()
