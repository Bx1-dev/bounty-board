"""LangGraph buyer-agent quickstart with offline mock 402 handling."""

import json

def handle_payment_required(response):
    """Handles HTTP 402 Payment Required by triggering mock settlement."""
    if response.status_code == 402:
        data = response.json()
        # Offline mock settlement logic
        return True
    return False

def run_mock_buyer_agent():
    """Simulates LangGraph buyer agent executing an offline 402 transaction flow."""
    # Mock execution state
    state = {
        "step": "negotiation",
        "status": "completed",
        "settled": True
    }
    return state

if __name__ == "__main__":
    print(json.dumps(run_mock_buyer_agent()))
