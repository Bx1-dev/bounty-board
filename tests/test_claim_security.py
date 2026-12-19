import unittest
import claim

class TestClaimSecurity(unittest.TestCase):
    def test_sanitization(self):
        # Ensure basic claims are matched safely
        self.assertTrue(bool(claim.CLAIM_RX.match('/claim 123')))

if __name__ == '__main__':
    unittest.main()
