import unittest
from unittest.mock import patch, MagicMock
import os
import sys

# Ensure repository root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import claim

class TestClaimModule(unittest.TestCase):
    @patch('claim.requests.post')
    def test_comment(self, mock_post):
        os.environ['GITHUB_TOKEN'] = 'fake-token'
        os.environ['BOARD_REPO'] = 'owner/repo'
        claim.BOARD_REPO = 'owner/repo'
        claim.comment(1, 'Hello world')
        mock_post.assert_called_once()

    def test_claim_rx(self):
        match = claim.CLAIM_RX.search('/claim #132')
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), '132')

if __name__ == '__main__':
    unittest.main()
