import unittest
from unittest.mock import patch, MagicMock
import claim

class TestClaimComprehensive(unittest.TestCase):
    @patch('claim.gh.post_json')
    @patch('claim.gh_get')
    def test_comment(self, mock_gh_get, mock_post):
        claim.comment(1, 'test body')
        mock_post.assert_called_once()

    def test_claim_rx(self):
        match = claim.CLAIM_RX.search('/claim #4437')
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), '4437')

if __name__ == '__main__':
    unittest.main()
