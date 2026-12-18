import unittest
from unittest.mock import patch, MagicMock
import claim

class TestClaimParsing(unittest.TestCase):
    def test_claim_regex(self):
        match = claim.CLAIM_RX.search("/claim #22")
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "22")

    def test_closes_regex(self):
        match = claim.CLOSES_RX.search("fixes #22")
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "22")

if __name__ == "__mainដែលមាន":
    unittest.main()
