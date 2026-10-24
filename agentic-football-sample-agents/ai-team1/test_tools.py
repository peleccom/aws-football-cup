#!/usr/bin/env python3
"""
Test the gateway tools with sample game_state data.
"""

import json

# Sample game_state for testing
SAMPLE_GAME_STATE = {
    "players": [
        # Team 0 (HOME) players
        {"playerId": 0, "teamId": 0, "position": {"x": -50, "y": 0}, "stamina": 85.0, "sprintCount": 3, "distanceCovered": 120.0},
        {"playerId": 1, "teamId": 0, "position": {"x": -30, "y": -10}, "stamina": 75.0, "sprintCount": 5, "distanceCovered": 150.0},
        {"playerId": 2, "teamId": 0, "position": {"x": -10, "y": 5}, "stamina": 65.0, "sprintCount": 8, "distanceCovered": 200.0},
        {"playerId": 3, "teamId": 0, "position": {"x": 20, "y": -15}, "stamina": 70.0, "sprintCount": 6, "distanceCovered": 180.0},
        {"playerId": 4, "teamId": 0, "position": {"x": 25, "y": 10}, "stamina": 80.0, "sprintCount": 4, "distanceCovered": 160.0},
        
        # Team 1 (AWAY) players
        {"playerId": 0, "teamId": 1, "position": {"x": 50, "y": 0}, "stamina": 90.0, "sprintCount": 2, "distanceCovered": 100.0},
        {"playerId": 1, "teamId": 1, "position": {"x": 35, "y": -8}, "stamina": 80.0, "sprintCount": 4, "distanceCovered": 130.0},
        {"playerId": 2, "teamId": 1, "position": {"x": 15, "y": 12}, "stamina": 70.0, "sprintCount": 7, "distanceCovered": 170.0},
        {"playerId": 3, "teamId": 1, "position": {"x": -15, "y": -20}, "stamina": 85.0, "sprintCount": 3, "distanceCovered": 140.0},
        {"playerId": 4, "teamId": 1, "position": {"x": -25, "y": 18}, "stamina": 75.0, "sprintCount": 5, "distanceCovered": 155.0},
    ],
    "ball": {
        "position": {"x": 18, "y": 5},
        "possessionAgentId": "agentId_3"
    }
}

def test_fatigue_monitor():
    """Test the fatigue monitor tool."""
    print("=== Testing Fatigue Monitor ===")
    
    # Simulate the tool input
    event = {
        "body": json.dumps({
            "game_state": SAMPLE_GAME_STATE,
            "team_id": 0,
            "player_id": 2  # Midfielder (covers most ground)
        })
    }
    
    # Import and test
    import sys
    sys.path.insert(0, "gateway_tools")
    from fatigue_monitor import lambda_handler
    
    result = lambda_handler(event, None)
    response = json.loads(result["body"])
    
    print(f"Player ID: {response.get('player_id')}")
    print(f"Fatigue Category: {response['fatigue_metrics'].get('fatigue_category')}")
    print(f"Stamina: {response['fatigue_metrics'].get('stamina')}")
    print(f"Recommendation: {response['recommendations'].get('action')}")
    print()


def test_get_defensive_assignment():
    """Test the defensive assignment tool."""
    print("=== Testing Get Defensive Assignment ===")
    
    event = {
        "body": json.dumps({
            "game_state": SAMPLE_GAME_STATE,
            "team_id": 0,
            "player_id": 1  # Defender
        })
    }
    
    import sys
    sys.path.insert(0, "gateway_tools")
    from get_defensive_assignment import lambda_handler
    
    result = lambda_handler(event, None)
    response = json.loads(result["body"])
    
    if "threats" in response:
        print(f"Found {len(response['threats'])} opponent threats")
        for threat in response["threats"][:3]:  # Show top 3
            print(f"  Player {threat['player_id']}: Threat {threat['threat_score']}, Distance {threat['distance_to_me']}")
        
        if response.get("recommended_mark"):
            print(f"Recommended mark: Player {response['recommended_mark']['player_id']}")
            print(f"Action: {response.get('action')}")
    else:
        print(f"Error: {response.get('error', 'Unknown error')}")
    print()


def test_calculate_pass_options():
    """Test the pass options tool."""
    print("=== Testing Calculate Pass Options ===")
    
    event = {
        "body": json.dumps({
            "game_state": SAMPLE_GAME_STATE,
            "team_id": 0,
            "player_id": 2  # Midfielder with ball
        })
    }
    
    import sys
    sys.path.insert(0, "gateway_tools")
    from calculate_pass_options import lambda_handler
    
    result = lambda_handler(event, None)
    response = json.loads(result["body"])
    
    if "pass_options" in response:
        print(f"Found {len(response['pass_options'])} pass options")
        for option in response["pass_options"][:3]:  # Show top 3
            print(f"  To Player {option['player_id']}: Success {option['success_probability']}, Risk {option['interception_risk']}")
    else:
        print(f"Error: {response.get('error', 'Unknown error')}")
    print()


def test_all_tools():
    """Test all gateway tools."""
    print("========================================")
    print("  Testing Gateway Tools")
    print("========================================")
    print()
    
    try:
        test_fatigue_monitor()
        test_get_defensive_assignment()
        test_calculate_pass_options()
        
        print("========================================")
        print("  All tool tests completed!")
        print("========================================")
        
    except Exception as e:
        print(f"Error during testing: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    test_all_tools()