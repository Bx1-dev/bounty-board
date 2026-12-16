import unittest
from unittest.mock import patch, MagicMock
import sys
import os

# Ensure root directory is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import claim

class TestClaimComprehensive(unittest.TestCase):
    def setUp(self):
        pass

    def test_claim_rx_matching(self):
        # Test regex pattern matching for /claim commands
        text_samples = [
            ("/claim 38", "38"),
            ("   /claim #38", "38"),
            ("Please /claim 123 now", "123"),
        ];
        for sample, expected in text_samples:
            match = claim.CLAIM_RX.search(sample)
            self.assertIsNotNone(match)
            self.assertEqual(match.group(1), expected)

    @patch('claim.gh.post_json')
    @patch('claim.gh_get')
    def test_original_claimant_empty(self, mock_get, mock_post):
        mock_get.return_value = []
        result = claim.original_claimant(38)
        self.assertIsNone(result)

if __name__ == '__main__':
    unittest.main()
