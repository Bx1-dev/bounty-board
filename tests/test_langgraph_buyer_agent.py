import unittest
from unittest.mock import MagicMock, patch
import sys
import os

# Ensure root directory is in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import langgraph_buyer_agent

class TestLangGraphBuyerAgent(unittest.TestCase):
    def setUp(self):
        pass

    def test_mock_402_flow(self):
        """Verify offline mock 402 payment and buyer agent loop."""
        result = langgraph_buyer_agent.run_mock_buyer_agent()
        self.assertIsNotNone(result)
        self.assertEqual(result.get("status"), "completed")

    def test_handle_payment_required(self):
        """Test handling of HTTP 402 Payment Required response."""
        mock_response = MagicMock()
        mock_response.status_code = 402
        mock_response.json.return_value = {"error": "Payment Required", "amount": 10}
        handled = langgraph_buyer_agent.handle_payment_required(mock_response)
        self.assertTrue(handled)

if __name__ == '__main__':
    unittest.main()
