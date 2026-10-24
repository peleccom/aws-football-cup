"""Gateway Tool: find_open_space

Finds the best open space on the field for a player to move to,
based on opponent positions and the target zone (attack/midfield/defense).

Uses a grid sampling approach to find the point farthest from all opponents
within the desired zone.

Deployed as a Lambda behind AgentCore Gateway.
"""

import json
import math
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def _distance(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.sqrt((x1 - x2) ** 2 + (y1 - y2) ** 2)


def _min_opponent_distance(x: float, y: float, opponents: list[dict]) -> float:
    if not opponents:
        return 999.0
    return min(_distance(x, y, o["x"], o["y"]) for o in opponents)


def _extract_player_data(game_state: dict, team_id: int, player_id: int):
    """Extract relevant player data from game_state."""
    players = game_state.get("players", [])
    
    # Find the requesting player and opponents
    my_player = None
    opponents = []
    
    for player in players:
        if player.get("playerId") == player_id and player.get("teamId") == team_id:
            my_player = player
        elif player.get("teamId") != team_id:
            opponents.append(player)
    
    return my_player, opponents


def lambda_handler(event, context):
    """Lambda handler compatible with agentcore.json interface.
    
    Expected input (from agentcore.json):
        game_state (dict): Current game state
        team_id (int): Team ID (0 or 1)
        player_id (int): Player ID (0-4)
        zone (str, optional): Zone preference ("attack", "midfield", "defense")
    """
    try:
        # Parse input
        body = json.loads(event.get("body", "{}"))
        game_state = body.get("game_state", {})
        team_id = body.get("team_id", 0)
        player_id = body.get("player_id", 0)
        zone = body.get("zone", "attack")  # "attack", "midfield", "defense"
        
        logger.info(f"find_open_space called for team {team_id}, player {player_id}, zone {zone}")
        
        # Extract data from game_state
        my_player, opponents = _extract_player_data(game_state, team_id, player_id)
        
        if not my_player:
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "error": f"Player {player_id} on team {team_id} not found in game state"
                })
            }
        
        my_position = my_player.get("position", {"x": 0, "y": 0})
        opponent_positions = [opp.get("position", {"x": 0, "y": 0}) for opp in opponents]
        
        # Determine team side
        team_side = "HOME" if team_id == 0 else "AWAY"

        # Define zone x-ranges based on team side
        if team_side == "HOME":
            zones = {"defense": (-55, -15), "midfield": (-15, 15), "attack": (15, 52)}
        else:
            zones = {"defense": (15, 55), "midfield": (-15, 15), "attack": (-52, -15)}

        x_min, x_max = zones.get(zone, zones["midfield"])
        y_min, y_max = -30, 30

        # Sample grid points and find the one with max distance from opponents
        best_point = None
        best_score = -1

        step = 5
        x = x_min
        while x <= x_max:
            y = y_min
            while y <= y_max:
                min_opp_dist = _min_opponent_distance(x, y, opponent_positions)
                # Penalize points too far from current position (prefer reachable space)
                my_dist = _distance(x, y, my_position["x"], my_position["y"])
                score = min_opp_dist - (my_dist * 0.15)

                if score > best_score:
                    best_score = score
                    best_point = {"x": round(x, 1), "y": round(y, 1)}
                y += step
            x += step

        min_opp = round(_min_opponent_distance(best_point["x"], best_point["y"], opponent_positions), 1)
        my_dist = round(_distance(best_point["x"], best_point["y"], my_position["x"], my_position["y"]), 1)

        return {
            "statusCode": 200,
            "body": json.dumps({
                "recommended_position": best_point,
                "nearest_opponent_distance": min_opp,
                "distance_from_current": my_dist,
                "zone": zone,
            }),
        }
        
    except Exception as e:
        logger.error(f"Error in find_open_space: {str(e)}")
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": f"Internal server error: {str(e)}"
            })
        }
