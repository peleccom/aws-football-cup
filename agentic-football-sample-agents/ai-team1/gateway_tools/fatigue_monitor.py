"""Fatigue monitor tool for AI soccer players.

Simple tool that analyzes player stamina levels and recommends when to conserve energy
or make substitutions based on fatigue patterns.
"""

import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def lambda_handler(event, context):
    """AWS Lambda handler for fatigue_monitor tool.
    
    Parameters:
        game_state (dict): Current game state
        team_id (int): Team ID (0 or 1)
        player_id (int): Player ID (0-4)
        
    Returns:
        dict: Fatigue analysis with recommendations
    """
    try:
        # Parse input
        body = json.loads(event.get("body", "{}"))
        game_state = body.get("game_state", {})
        team_id = body.get("team_id", 0)
        player_id = body.get("player_id", 0)
        
        logger.info(f"Fatigue monitor called for team {team_id}, player {player_id}")
        
        # Extract player data from game state
        players = game_state.get("players", [])
        target_player = None
        
        for player in players:
            if player.get("playerId") == player_id and player.get("teamId") == team_id:
                target_player = player
                break
        
        if not target_player:
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "error": f"Player {player_id} on team {team_id} not found in game state"
                })
            }
        
        # Calculate fatigue metrics
        stamina = target_player.get("stamina", 100.0)
        sprint_count = target_player.get("sprintCount", 0)
        distance_covered = target_player.get("distanceCovered", 0.0)
        
        # Simple fatigue algorithm
        fatigue_level = 100.0 - stamina
        sprint_fatigue = sprint_count * 5  # Each sprint adds 5% fatigue
        distance_fatigue = distance_covered / 100  # Every 100m adds 1% fatigue
        
        total_fatigue = min(100.0, fatigue_level + sprint_fatigue + distance_fatigue)
        
        # Determine fatigue category
        if total_fatigue < 30:
            fatigue_category = "LOW"
            recommendation = "Play normally, stamina is good"
            conserve_energy = False
        elif total_fatigue < 60:
            fatigue_category = "MODERATE"
            recommendation = "Consider conserving energy, avoid unnecessary sprints"
            conserve_energy = True
        else:
            fatigue_category = "HIGH"
            recommendation = "Conserve energy heavily, consider substitution if available"
            conserve_energy = True
        
        # Calculate recovery time (simplified)
        recovery_ticks = int(total_fatigue / 2)  # Approximate ticks to recover
        
        # Response
        response = {
            "player_id": player_id,
            "team_id": team_id,
            "fatigue_metrics": {
                "stamina": stamina,
                "fatigue_level": total_fatigue,
                "fatigue_category": fatigue_category,
                "sprint_count": sprint_count,
                "distance_covered": distance_covered,
                "recovery_ticks_needed": recovery_ticks
            },
            "recommendations": {
                "action": recommendation,
                "conserve_energy": conserve_energy,
                "suggested_actions": [
                    "Reduce sprinting" if conserve_energy else "Maintain current pace",
                    "Position strategically to minimize running",
                    "Communicate with teammates for support"
                ]
            },
            "alert": total_fatigue > 70
        }
        
        return {
            "statusCode": 200,
            "body": json.dumps(response)
        }
        
    except Exception as e:
        logger.error(f"Error in fatigue_monitor: {str(e)}")
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": f"Internal server error: {str(e)}"
            })
        }
