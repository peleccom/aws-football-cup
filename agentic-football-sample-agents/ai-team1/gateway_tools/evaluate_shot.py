"""Gateway Tool: evaluate_shot

Evaluates shot success probability from a given position,
considering distance to goal, angle, and goalkeeper position.

Deployed as a Lambda behind AgentCore Gateway.
"""

import json
import math
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Goal center positions
GOAL_HOME = {"x": -55, "y": 0}  # HOME team's goal
GOAL_AWAY = {"x": 55, "y": 0}   # AWAY team's goal
GOAL_HALF_WIDTH = 5.0  # approximate half-width of goal


def _distance(p1: dict, p2: dict) -> float:
    return math.sqrt((p1["x"] - p2["x"]) ** 2 + (p1["y"] - p2["y"]) ** 2)


def _extract_player_data(game_state: dict, team_id: int, player_id: int):
    """Extract relevant player data from game_state."""
    players = game_state.get("players", [])
    
    # Find the shooter and opponents
    shooter = None
    goalkeeper = None
    blockers = []
    
    for player in players:
        if player.get("playerId") == player_id and player.get("teamId") == team_id:
            shooter = player
        elif player.get("teamId") != team_id:
            if player.get("playerId") == 0:  # Goalkeeper is player 0
                goalkeeper = player
            else:
                blockers.append(player)
    
    return shooter, goalkeeper, blockers


def lambda_handler(event, context):
    """Lambda handler compatible with agentcore.json interface.
    
    Expected input (from agentcore.json):
        game_state (dict): Current game state
        team_id (int): Team ID (0 or 1)
        player_id (int): Player ID (0-4)
    """
    try:
        # Parse input
        body = json.loads(event.get("body", "{}"))
        game_state = body.get("game_state", {})
        team_id = body.get("team_id", 0)
        player_id = body.get("player_id", 0)
        
        logger.info(f"evaluate_shot called for team {team_id}, player {player_id}")
        
        # Extract data from game_state
        shooter, goalkeeper, blockers = _extract_player_data(game_state, team_id, player_id)
        
        if not shooter:
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "error": f"Player {player_id} on team {team_id} not found in game state"
                })
            }
        
        shooter_pos = shooter.get("position", {"x": 0, "y": 0})
        
        # If goalkeeper not found, use default position
        if goalkeeper:
            gk_pos = goalkeeper.get("position", {"x": 55 if team_id == 0 else -55, "y": 0})
        else:
            gk_pos = {"x": 55 if team_id == 0 else -55, "y": 0}
        
        blocker_positions = [blocker.get("position", {"x": 0, "y": 0}) for blocker in blockers]
        
        # Determine team side
        team_side = "HOME" if team_id == 0 else "AWAY"
        
        # Target goal (opponent's goal)
        goal = GOAL_AWAY if team_side == "HOME" else GOAL_HOME

        dist_to_goal = _distance(shooter_pos, goal)
        dist_gk_to_goal = _distance(gk_pos, goal)

        # Angle factor: wider angle = better chance
        dy = abs(shooter_pos["y"])
        angle_to_goal = math.atan2(GOAL_HALF_WIDTH, dist_to_goal)
        angle_factor = min(1.0, angle_to_goal / 0.15)

        # Distance factor: closer = better
        distance_factor = max(0.0, 1.0 - (dist_to_goal / 55.0))

        # GK positioning factor: GK off-center = better chance
        gk_offset = abs(gk_pos["y"])
        gk_factor = min(1.0, gk_offset / 8.0) * 0.3

        # GK distance factor: GK far from goal = better
        gk_dist_factor = min(1.0, dist_gk_to_goal / 15.0) * 0.2

        # Blocker penalty
        blocker_penalty = 0.0
        for b in blocker_positions:
            b_dist = _distance(shooter_pos, b)
            if b_dist < 10:
                blocker_penalty += (10 - b_dist) / 10.0 * 0.15
        blocker_penalty = min(blocker_penalty, 0.4)

        probability = round(
            max(0.02, min(0.95,
                (distance_factor * 0.45) + (angle_factor * 0.25) + gk_factor + gk_dist_factor - blocker_penalty
            )), 2
        )

        # Recommend aim location based on GK position
        if gk_pos["y"] > 1:
            aim = "BL" if shooter_pos["y"] > 0 else "BR"
        elif gk_pos["y"] < -1:
            aim = "TL" if shooter_pos["y"] > 0 else "TR"
        else:
            aim = "TR" if shooter_pos["y"] <= 0 else "TL"

        recommended_power = round(min(1.0, 0.6 + (dist_to_goal / 80.0)), 2)

        return {
            "statusCode": 200,
            "body": json.dumps({
                "success_probability": probability,
                "distance_to_goal": round(dist_to_goal, 1),
                "recommended_aim": aim,
                "recommended_power": recommended_power,
                "should_shoot": probability > 0.25,
            }),
        }
        
    except Exception as e:
        logger.error(f"Error in evaluate_shot: {str(e)}")
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": f"Internal server error: {str(e)}"
            })
        }
