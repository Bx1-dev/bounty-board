import os
import sys
from bot import BountyBroker

def main():
    """
    Main entry point for the Bounty Broker solver.
    This script executes the autonomous heartbeat required by the AGENTS.md mission.
    """
    print("--- BOUNTY-BROKER AUTONOMOUS AGENT ---")
    
    try:
        # 1. Initialize the broker
        broker = BountyBroker()
        
        # 2. Execute Heartbeat
        # In a real scenario, this would be triggered by GitHub Actions or a cron job
        broker.run()
        
        # 3. Report
        print("Success: Pipeline executed and state updated.")
        
    except Exception as e:
        print(f"Error during execution: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
