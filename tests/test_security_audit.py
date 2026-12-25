import unittest
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import security_audit

class TestSecurityAudit(unittest.TestCase):
    def test_security_check(self):
        """Verify security audit scanner passes cleanly."""
        audit_result = security_audit.run_audit()
        self.assertIsInstance(audit_result, dict)
        self.assertEqual(audit_result.get("status"), "passed")

if __name__ == '__main__':
    unittest.main()
