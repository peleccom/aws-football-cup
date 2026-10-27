"""Gateway Tool: get_defensive_assignment

Ranks opponent players by threat level and recommends which opponent
a defender should mark, based on proximity to goal, ball possession,
and positioning.

Deployed as a Lambda behind AgentCore Gateway.
"""

import json
import math
import logging

from _field_geometry import get_goal_positions, get_pitch_bounds
from _state_utils import player_idx, split_players

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def _distance(p1: dict, p2: dict) -> float:
    return math.sqrt((p1["x"] - p2["x"]) ** 2 + (p1["y"] - p2["y"]) ** 2)


def _extract_player_data(game_state: dict, team_id: int, player_id: int):
    """Extract relevant player and opponent data from game_state."""
    ball = game_state.get("ball", {})
    my_player, _, opponents = split_players(game_state, team_id, player_id)
    return my_player, opponents, ball


def lambda_handler(event, context):
    """Lambda handler compatible with agentcore.json interface.
    
    Expected input (from agentcore.json):
        game_state (dict): Current game state
        team_id (int): Team ID (0 or 1)
        player_id (int): Player ID (0-4)
    """
    try:
        # Parse input
        # Gateway passes arguments directly; a body-wrapped event is also accepted.
        body = event if "game_state" in event else json.loads(event.get("body") or "{}")
        game_state = body.get("game_state", {})
        team_id = body.get("team_id", 0)
        player_id = body.get("player_id", 0)
        
        logger.info(f"get_defensive_assignment called for team {team_id}, player {player_id}")
        
        # Extract data from game_state
        my_player, opponents, ball = _extract_player_data(game_state, team_id, player_id)
        
        if not my_player:
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "error": f"Player {player_id} on team {team_id} not found in game state"
                })
            }
        
        my_position = my_player.get("position", {"x": 0, "y": 0})
        my_goal_x, _ = get_goal_positions(game_state, team_id)
        _, half_x, _, _ = get_pitch_bounds(game_state)
        my_goal = {"x": my_goal_x, "y": 0}
        
        ball_pos = ball.get("position", {"x": 0, "y": 0})
        ball_possession_player_id = ball.get("possessionAgentId", "")

        threats = []
        for opp in opponents:
            pos = opp.get("position", {"x": 0, "y": 0})
            opp_player_id = player_idx(opp)
            
            dist_to_goal = _distance(pos, my_goal)
            dist_to_ball = _distance(pos, ball_pos)
            dist_to_me = _distance(pos, my_position)

            # Threat score: closer to goal = more dangerous
            goal_threat = max(0, 1.0 - (dist_to_goal / max(half_x * 1.45, 1.0)))

            # Ball proximity bonus
            near_ball = max(half_x * (10.0 / 55.0), 0.8)
            support_ball = max(half_x * (20.0 / 55.0), 1.5)
            ball_bonus = 0.3 if dist_to_ball < near_ball else (0.15 if dist_to_ball < support_ball else 0)

            # Has ball bonus
            has_ball = str(opp_player_id) in str(ball_possession_player_id)
            possession_bonus = 0.4 if has_ball else 0.0

            threat_score = round(goal_threat + ball_bonus + possession_bonus, 2)

            threats.append({
                "player_id": opp_player_id,
                "threat_score": threat_score,
                "distance_to_goal": round(dist_to_goal, 1),
                "distance_to_me": round(dist_to_me, 1),
                "has_ball": has_ball,
                "recommended_tightness": "TIGHT" if threat_score > 0.7 else "LOOSE",
            })

        threats.sort(key=lambda x: x["threat_score"], reverse=True)

        top_threat = threats[0] if threats else None

        return {
            "statusCode": 200,
            "body": json.dumps({
                "threats": threats,
                "recommended_mark": top_threat,
                "action": "MARK" if top_threat and top_threat["distance_to_me"] < max(half_x * (30.0 / 55.0), 2.0) else "INTERCEPT",
            }),
        }
        
    except Exception as e:
        logger.error(f"Error in get_defensive_assignment: {str(e)}")
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": f"Internal server error: {str(e)}"
            })
        }
