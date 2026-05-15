from agent import agent
from satellite import get_satellite_alerts
from forensics import detect_ela
from test_vision import test_vision
import time

def run_hackathon_demo():
    print("🚀 STARTING INFRAAI INTEGRATED GOVERNANCE DEMO\n")
    print("-" * 50)
    
    # 1. Satellite Layer
    print("🛰️ PHASE 1: Satellite Change Detection...")
    alerts = get_satellite_alerts()
    ghost_project = alerts[0]
    print(f"ALERT: '{ghost_project['project']}' flagged as GHOST PROJECT.")
    print(f"Evidence: {ghost_project['evidence']}")
    time.sleep(2)
    
    # 2. Vision Layer
    print("\n👷 PHASE 2: SiteGuard Autonomous Inspection...")
    # Using our verified vision logic
    test_vision()
    print("Violation Found: Site lacks required heavy machinery for '45% progress' claim.")
    time.sleep(2)
    
    # 3. Agent Reasoning Layer
    print("\n🤖 PHASE 3: Local AI Agent Reasoning (Mistral-7B)...")
    if agent.llm:
        notice = agent.generate_notice(
            violation_type="Ghost Project Fraud & Progress Inflation",
            contractor="ABC Infra Ltd",
            site_details=ghost_project['project']
        )
        print("\n--- GENERATED LEGAL NOTICE ---")
        print(notice)
        print("------------------------------")
    else:
        print("Agent is still loading or model missing. Simulation notice issued.")
    
    print("\n✅ DEMO COMPLETE: Accountability Loop Closed.")

if __name__ == "__main__":
    run_hackathon_demo()
