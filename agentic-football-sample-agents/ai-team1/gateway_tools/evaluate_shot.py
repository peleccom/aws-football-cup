"""Gateway Tool: evaluate_shot

Evaluates shot success probability from a given position,
considering distance to goal, angle, and goalkeeper position.

Deployed as a Lambda behind AgentCore Gateway. The Gateway passes the tool
arguments directly as the event (game_state, team_id, player_id). A
body-wrapped event (API Gateway style) is also accepted.

Returns a plain dict. Errors are returned as {"error": ...} so the caller
can tell a refusal from a valid evaluation.
"""

import json
import math
import logging

from _field_geometry import get_goal_positions, get_pitch_bounds
from _state_utils import player_idx, split_players

logger = logging.getLogger()
logger.setLevel(logging.INFO)

GOAL_HALF_WIDTH = 0.6  # effective scoring zone, full width 1.2 units


def _distance(p1: dict, p2: dict) -> float:
    return math.sqrt((p1["x"] - p2["x"]) ** 2 + (p1["y"] - p2["y"]) ** 2)


def _extract_player_data(game_state: dict, team_id: int, player_id: int):
    """Extract relevant player data from game_state."""
    shooter, _, opponents = split_players(game_state, team_id, player_id)
    goalkeeper = None
    blockers = []

    for player in opponents:
        if player_idx(player) == 0:  # Goalkeeper is player 0
            goalkeeper = player
        else:
            blockers.append(player)

    return shooter, goalkeeper, blockers


def _read_args(event: dict) -> dict:
    """Arguments from a direct Gateway call, or from a body-wrapped event."""
    if "game_state" in event:
        return event
    return json.loads(event.get("body") or "{}")


def evaluate(game_state: dict, team_id: int, player_id: int) -> dict:
    shooter, goalkeeper, blockers = _extract_player_data(game_state, team_id, player_id)
    if not shooter:
        return {"error": f"Player {player_id} on team {team_id} not found in game state"}

    shooter_pos = shooter.get("position", {"x": 0, "y": 0})

    _, half_x, _, _ = get_pitch_bounds(game_state)
    _, opp_goal_x = get_goal_positions(game_state, team_id)

    # If goalkeeper not found, use default position
    if goalkeeper:
        gk_pos = goalkeeper.get("position", {"x": opp_goal_x, "y": 0})
    else:
        gk_pos = {"x": opp_goal_x, "y": 0}

    blocker_positions = [blocker.get("position", {"x": 0, "y": 0}) for blocker in blockers]

    goal = {"x": opp_goal_x, "y": 0}

    dist_to_goal = _distance(shooter_pos, goal)
    dist_gk_to_goal = _distance(gk_pos, goal)

    # Angle factor: wider angle = better chance
    angle_to_goal = math.atan2(GOAL_HALF_WIDTH, dist_to_goal)
    angle_factor = min(1.0, angle_to_goal / 0.15)

    # Distance factor: closer = better
    distance_factor = max(0.0, 1.0 - (dist_to_goal / max(half_x, 1.0)))

    # GK positioning factor: GK off-center = better chance
    gk_offset = abs(gk_pos["y"])
    gk_factor = min(1.0, gk_offset / max(0.93, 0.5)) * 0.3  # GK lateral threshold ~0.93 units

    # GK distance factor: GK far from goal = better
    gk_dist_factor = min(1.0, dist_gk_to_goal / max(1.75, 1.0)) * 0.2  # GK distance threshold ~1.75 units

    # Blocker penalty
    blocker_penalty = 0.0
    for b in blocker_positions:
        b_dist = _distance(shooter_pos, b)
        blocker_range = max(1.16, 0.8)  # Blocker influence range ~1.16 units
        if b_dist < blocker_range:
            blocker_penalty += (blocker_range - b_dist) / blocker_range * 0.15
    blocker_penalty = min(blocker_penalty, 0.4)

    probability = round(
        max(0.02, min(0.95,
            (distance_factor * 0.45) + (angle_factor * 0.25) + gk_factor + gk_dist_factor - blocker_penalty
        )), 2
    )

    # Recommend aim location based on GK position relative to goal center
    # Y is the lateral left/right axis. Goal labels are interpreted by the
    # match engine; use the opposing goalkeeper's lateral position to choose.
    # Use tighter threshold (0.8) to prefer corner shots over center
    lateral_threshold = 0.8  # GK must be 0.8+ units off-center to trigger opposite corner
    if gk_pos["y"] > lateral_threshold:
        # GK on +Y side, aim for -Y corner
        aim = "BR" if opp_goal_x > 0 else "BL"
    elif gk_pos["y"] < -lateral_threshold:
        # GK on -Y side, aim for +Y corner
        aim = "TR" if opp_goal_x > 0 else "TL"
    else:
        # GK centered, aim for +Y corner by default
        aim = "TR" if opp_goal_x > 0 else "TL"

    # Keep midfield shots controlled; full power is reserved for very long shots.
    recommended_power = round(min(0.78, max(0.45, 0.45 + dist_to_goal / 25.0)), 2)

    return {
        "success_probability": probability,
        "distance_to_goal": round(dist_to_goal, 1),
        "recommended_aim": aim,
        "recommended_power": recommended_power,
        "should_shoot": probability > 0.25,
    }


def lambda_handler(event, context):
    """Gateway entry point. Returns a plain dict (not an HTTP envelope)."""
    try:
        args = _read_args(event or {})
        game_state = args.get("game_state", {})
        team_id = int(args.get("team_id", 0))
        player_id = int(args.get("player_id", 0))

        logger.info(f"evaluate_shot called for team {team_id}, player {player_id}")
        return evaluate(game_state, team_id, player_id)
    except Exception as e:
        logger.error(f"Error in evaluate_shot: {str(e)}")
        return {"error": f"Internal server error: {str(e)}"}
