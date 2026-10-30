"""Invoke handler for Memory+Gateway-enabled agents.

Combines capabilities from:
- gateway_invoke_handler.py: MCP Gateway context for tools
- agent_base.py: Standard error handling and fallback logic
- Memory: Automatic session management via session_manager

The session_manager handles memory persistence automatically.
"""

import contextlib
import json
from concurrent.futures import ThreadPoolExecutor
import math
import os
import threading
import time
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timedelta, timezone
from typing import Callable
from strands import Agent, tool
from strands.tools.mcp.mcp_client import MCPClient

from agent_base import parse_prompt, team_id_from
from field_geometry import HALF_X, HALF_Y, get_goal_positions, get_pitch_bounds
from parsing import parse_commands
from shared_prompt import POSITION_COMMANDS, POSITION_ANALYSIS, ANALYSIS_SPEC
from state import summarize_state, holder_is_me
from fallback import FallbackConfig, build_last_resort


# The pitch is a fixed coordinate system, so publish the MOVE_TO clamp bounds
# once at import time instead of recomputing + rewriting them every tick.
_MIN_X, _MAX_X, _MIN_Y, _MAX_Y = get_pitch_bounds()
os.environ["MATCH_FIELD_MIN_X"] = str(_MIN_X)
os.environ["MATCH_FIELD_MAX_X"] = str(_MAX_X)
os.environ["MATCH_FIELD_MIN_Y"] = str(_MIN_Y)
os.environ["MATCH_FIELD_MAX_Y"] = str(_MAX_Y)


def _match_session_id(payload: dict, prompt_data: dict, context) -> str | None:
    for source in (payload, prompt_data, prompt_data.get("gameState", {})):
        for key in ("sessionId", "session_id", "matchId", "match_id", "gameId", "game_id"):
            value = source.get(key)
            if value:
                return str(value)
    for key in ("session_id", "sessionId", "match_id", "matchId"):
        value = getattr(context, key, None)
        if value:
            return str(value)
    return None


def _player_by_index(players: list, team_id: int, idx: int, want_same_team: bool):
    for p in players:
        is_home = str(p.get("teamCode", "")).lower() == "home"
        same = is_home == (team_id == 0)
        if same == want_same_team and _player_idx_of(p) == idx:
            return p
    return None


def _player_idx_of(player: dict):
    agent_id = str(player.get("agentId", ""))
    try:
        return int(agent_id.rsplit("_", 1)[-1])
    except ValueError:
        return None


def _pass_distance(p1: dict, p2: dict) -> float:
    return math.hypot(float(p1.get("x", 0)) - float(p2.get("x", 0)),
                      float(p1.get("y", 0)) - float(p2.get("y", 0)))


# The Gateway tool was written for a +-55 pitch: an opponent within 8 units of the
# pass lane intercepts, and success falls by distance/120. On the real 6.4 half-length
# pitch 8 units covers everything, so every pass looked 0.8-0.95 risky. Rescaled.
_PITCH_SCALE = HALF_X / 55.0
LANE_RADIUS = 8.0 * _PITCH_SCALE
DISTANCE_PENALTY = 120.0 * _PITCH_SCALE


def _pass_interception_risk(passer: dict, receiver: dict, opponents: list[dict]) -> float:
    """Direct copy of the Gateway pass-lane risk calculation."""
    pass_dist = _pass_distance(passer, receiver)
    if pass_dist < 1:
        return 0.0
    dx = receiver["x"] - passer["x"]
    dy = receiver["y"] - passer["y"]
    risk = 0.0
    for opp in opponents:
        ox = opp["x"] - passer["x"]
        oy = opp["y"] - passer["y"]
        t = max(0.0, min(1.0, (ox * dx + oy * dy) / (pass_dist ** 2)))
        closest = {"x": passer["x"] + t * dx, "y": passer["y"] + t * dy}
        lane_dist = _pass_distance(opp, closest)
        if lane_dist < LANE_RADIUS:
            risk = max(risk, 1.0 - lane_dist / LANE_RADIUS)
    return min(risk, 0.95)


def direct_pass_options(game_state: dict, team_id: int, passer_id: int) -> list[dict]:
    """Calculate pass probabilities locally, with no LLM, tool, or Gateway call."""
    players = game_state.get("players", []) or []
    same_team = [p for p in players if _is_home(p) == (team_id == 0)]
    opponents = [p for p in players if _is_home(p) != (team_id == 0)]
    passer = next((p for p in same_team if _player_idx_of(p) == passer_id), None)
    if not passer:
        return []
    passer_pos = passer.get("position") or {"x": 0, "y": 0}
    opponent_positions = [p.get("position") or {"x": 0, "y": 0} for p in opponents]
    options = []
    for teammate in same_team:
        receiver_id = _player_idx_of(teammate)
        if receiver_id == passer_id:
            continue
        receiver_pos = teammate.get("position") or {"x": 0, "y": 0}
        distance = round(_pass_distance(passer_pos, receiver_pos), 1)
        risk = _pass_interception_risk(passer_pos, receiver_pos, opponent_positions)
        success = round(max(0.05, 1.0 - risk - distance / DISTANCE_PENALTY), 2)
        options.append({
            "player_id": receiver_id,
            "distance": distance,
            "interception_risk": round(risk, 2),
            "success_probability": success,
            "recommended_type": "GROUND" if distance < 20 else ("THROUGH" if success > 0.5 else "AERIAL"),
        })
    return sorted(options, key=lambda item: item["success_probability"], reverse=True)


def direct_pass_options_for_team(game_state: dict, team_id: int) -> list[dict]:
    """Run every passer calculation and keep only the six best team options."""
    players = game_state.get("players", []) or []
    ids = [_player_idx_of(p) for p in players if _is_home(p) == (team_id == 0)]
    all_options = []
    for passer_id in ids:
        if passer_id is None:
            continue
        for option in direct_pass_options(game_state, team_id, passer_id):
            all_options.append({"passer_id": passer_id, **option})
    return sorted(all_options, key=lambda item: item["success_probability"], reverse=True)[:6]


def direct_evaluate_shot(game_state: dict, team_id: int, player_id: int) -> dict:
    """Direct copy of evaluate_shot for one player; no Gateway call."""
    players = game_state.get("players", []) or []
    ours = [p for p in players if _is_home(p) == (team_id == 0)]
    opponents = [p for p in players if _is_home(p) != (team_id == 0)]
    shooter = next((p for p in ours if _player_idx_of(p) == player_id), None)
    if not shooter:
        return {"player_id": player_id, "error": "player not found"}

    _, opponent_goal_x = get_goal_positions(game_state, team_id)
    shooter_pos = shooter.get("position") or {"x": 0, "y": 0}
    goalkeeper = next((p for p in opponents if _player_idx_of(p) == 0), None)
    gk_pos = (goalkeeper or {}).get("position") or {"x": opponent_goal_x, "y": 0}
    blockers = [(p.get("position") or {"x": 0, "y": 0}) for p in opponents if _player_idx_of(p) != 0]
    goal = {"x": opponent_goal_x, "y": 0}
    dist_to_goal = _pass_distance(shooter_pos, goal)
    dist_gk_to_goal = _pass_distance(gk_pos, goal)
    half_x = _MAX_X
    GOAL_HALF_WIDTH = 0.6  # effective scoring zone for shot probability calculation
    angle_factor = min(1.0, math.atan2(GOAL_HALF_WIDTH, dist_to_goal) / 0.15)
    distance_factor = max(0.0, 1.0 - dist_to_goal / max(half_x, 1.0))
    gk_factor = min(1.0, abs(float(gk_pos.get("y", 0))) / max(0.93, 0.5)) * 0.3
    gk_dist_factor = min(1.0, dist_gk_to_goal / max(1.75, 1.0)) * 0.2
    blocker_penalty = 0.0
    blocker_range = max(1.16, 0.8)
    for blocker in blockers:
        distance = _pass_distance(shooter_pos, blocker)
        if distance < blocker_range:
            blocker_penalty += (blocker_range - distance) / blocker_range * 0.15
    probability = round(max(0.02, min(0.95,
        distance_factor * 0.45 + angle_factor * 0.25 + gk_factor + gk_dist_factor - min(blocker_penalty, 0.4)
    )), 2)
    # Recommend aim location based on GK position relative to goal center
    # Y is the lateral left/right axis; keep aim selection based on the
    # goalkeeper's lateral position rather than treating Y as height.
    # Use tighter threshold (0.8) to prefer corner shots
    threshold = 0.8  # GK must be 0.8+ units off-center to trigger opposite corner
    if float(gk_pos.get("y", 0)) > threshold:
        # GK on +Y side, aim for -Y corner
        aim = "BR" if opponent_goal_x > 0 else "BL"
    elif float(gk_pos.get("y", 0)) < -threshold:
        # GK on -Y side, aim for +Y corner
        aim = "TR" if opponent_goal_x > 0 else "TL"
    else:
        # GK centered, aim for +Y corner by default
        aim = "TR" if opponent_goal_x > 0 else "TL"
    result = {
        "player_id": player_id,
        "success_probability": probability,
        "distance_to_goal": round(dist_to_goal, 1),
        "recommended_aim": aim,
        # Keep midfield shots controlled; full power is reserved for very long shots.
        "recommended_power": round(min(0.78, max(0.45, 0.45 + dist_to_goal / 25.0)), 2),
        "should_shoot": probability > 0.25,
    }
    my_goal_x, _ = get_goal_positions(game_state, team_id)
    attack_sign = 1 if opponent_goal_x > my_goal_x else -1
    on_opponent_half = float(shooter_pos.get("x", 0)) * attack_sign > 0
    if player_id in (3, 4) and on_opponent_half and dist_to_goal <= 20.0:
        result["optimal_shot_aim"] = aim
        result["optimal_shot_power"] = result["recommended_power"]
    return result


def direct_shot_evaluations_for_team(game_state: dict, team_id: int) -> list[dict]:
    """Evaluate shots for every player on our team."""
    return [direct_evaluate_shot(game_state, team_id, _player_idx_of(p))
            for p in game_state.get("players", []) or []
            if _is_home(p) == (team_id == 0) and _player_idx_of(p) is not None]


def direct_find_open_space(game_state: dict, team_id: int, player_id: int, zone: str) -> dict:
    """Direct copy of find_open_space grid scoring; no Gateway call."""
    players = game_state.get("players", []) or []
    player = next((p for p in players
                   if _is_home(p) == (team_id == 0) and _player_idx_of(p) == player_id), None)
    if not player:
        return {"player_id": player_id, "zone": zone, "error": "player not found"}
    opponents = [p for p in players if _is_home(p) != (team_id == 0)]
    min_x, max_x, min_y, max_y = _MIN_X, _MAX_X, _MIN_Y, _MAX_Y
    half_x = max(abs(min_x), abs(max_x))
    # Attack zone ends at x=6.0 (not x=6.4) to give forwards better shooting angles
    if team_id == 0:
        zones = {
            "defense": (min_x, min_x + half_x * 0.72),  # -6.4 to -1.8
            "midfield": (-half_x * 0.27, half_x * 0.27),  # -1.73 to +1.73
            "attack": (half_x * 0.27, half_x * 0.94),  # +1.73 to +6.0
        }
    else:
        zones = {
            "defense": (max_x - half_x * 0.72, max_x),  # +1.8 to +6.4
            "midfield": (-half_x * 0.27, half_x * 0.27),  # -1.73 to +1.73
            "attack": (-half_x * 0.94, -half_x * 0.27),  # -6.0 to -1.73
        }
    x_min, x_max = zones.get(zone, zones["midfield"])
    if player_id in FORWARD_IDS and zone == "attack":
        # Keep forwards inside the central attacking corridor instead of the
        # touchline, where their shooting angle becomes too acute.
        min_y = max(min_y, -2.0)
        max_y = min(max_y, 2.0)
    current = player.get("position") or {"x": 0, "y": 0}
    opponent_positions = [p.get("position") or {"x": 0, "y": 0} for p in opponents]
    step = max(0.5, round(half_x / 12.0, 1))

    def nearest_opp(x: float, y: float) -> float:
        if not opponent_positions:
            return 999.0
        return min(math.hypot(x - o.get("x", 0), y - o.get("y", 0)) for o in opponent_positions)

    best_point = None
    best_score = -1.0
    x = x_min
    while x <= x_max:
        y = min_y
        while y <= max_y:
            open_distance = nearest_opp(x, y)
            current_distance = math.hypot(x - current.get("x", 0), y - current.get("y", 0))
            score = open_distance - current_distance * 0.15
            if score > best_score:
                best_score = score
                best_point = {"x": round(x, 1), "y": round(y, 1)}
            y += step
        x += step
    return {
        "player_id": player_id,
        "zone": zone,
        "recommended_position": best_point,
        "nearest_opponent_distance": round(nearest_opp(best_point["x"], best_point["y"]), 1),
        "distance_from_current": round(math.hypot(
            best_point["x"] - current.get("x", 0), best_point["y"] - current.get("y", 0)
        ), 1),
    }


def direct_open_spaces_for_team(game_state: dict, team_id: int) -> list[dict]:
    """Find a role-appropriate open space for every player on our team."""
    zones = {0: "defense", 1: "defense", 2: "midfield", 3: "attack", 4: "attack"}
    return [direct_find_open_space(game_state, team_id, _player_idx_of(p), zones.get(_player_idx_of(p), "midfield"))
            for p in game_state.get("players", []) or []
            if _is_home(p) == (team_id == 0) and _player_idx_of(p) is not None]


def direct_defensive_assignment(game_state: dict, team_id: int, player_id: int) -> dict:
    """Direct copy of get_defensive_assignment for the current player."""
    players = game_state.get("players", []) or []
    me = next((p for p in players if _is_home(p) == (team_id == 0) and _player_idx_of(p) == player_id), None)
    if not me:
        return {"player_id": player_id, "error": "player not found"}
    opponents = [p for p in players if _is_home(p) != (team_id == 0)]
    ball = game_state.get("ball", {}) or {}
    ball_pos = ball.get("position") or {"x": 0, "y": 0}
    my_goal_x, _ = get_goal_positions(game_state, team_id)
    my_pos = me.get("position") or {"x": 0, "y": 0}
    threats = []
    for opponent in opponents:
        pos = opponent.get("position") or {"x": 0, "y": 0}
        opponent_id = _player_idx_of(opponent)
        goal_distance = _pass_distance(pos, {"x": my_goal_x, "y": 0})
        ball_distance = _pass_distance(pos, ball_pos)
        me_distance = _pass_distance(pos, my_pos)
        goal_threat = max(0.0, 1.0 - goal_distance / max(HALF_X * 1.45, 1.0))
        near_ball = max(HALF_X * (10.0 / 55.0), 0.8)
        support_ball = max(HALF_X * (20.0 / 55.0), 1.5)
        ball_bonus = 0.3 if ball_distance < near_ball else (0.15 if ball_distance < support_ball else 0.0)
        # agentId_N exists once per team, so a bare id match also flags the opponent
        # sharing our holder's index; require the holder to be on the opponent team.
        has_ball = str(ball.get("possessionAgentId", "")) == str(opponent.get("agentId", "")) and \
            _ball_owner_near(game_state, team_id) == "them"
        score = round(goal_threat + ball_bonus + (0.4 if has_ball else 0.0), 2)
        threats.append({"player_id": opponent_id, "threat_score": score,
                        "distance_to_me": round(me_distance, 1), "has_ball": has_ball,
                        "recommended_tightness": "TIGHT" if score > 0.7 else "LOOSE"})
    threats.sort(key=lambda item: item["threat_score"], reverse=True)
    top = threats[0] if threats else None
    return {"player_id": player_id, "threats": threats[:3],
            "recommended_mark": top,
            "action": "MARK" if top and top["distance_to_me"] < max(HALF_X * (30.0 / 55.0), 2.0) else "INTERCEPT"}


# Lateral distance (field units) inside which the goalkeeper counts as central.
GK_CENTRAL_Y = 1.0
GK_ZONE_RADIUS = 3.0  # the keeper never goes farther than this from the centre of its own goal line
GK_MAX_DEPTH = GK_ZONE_RADIUS
GK_TRACK_Y = 0.5     # goalkeeper y = ball y * this (arc between ball and goal), clamped to GK_MAX_Y
GK_MAX_Y = 2.0  # lateral limit while tracking the ball; the zone circle still caps the total distance
GK_CATCH_FRACTION = 0.11  # of the pitch half-length: ball this close to the keeper (and not ours) -> PRESS_BALL / INTERCEPT
GK_CATCH_MIN = 1.5


def _aim_for_open_goal(shooter_y: float, gk_y: float | None) -> str:
    """Pick the goal corner furthest from the goalkeeper (same mapping as evaluate_shot)."""
    if gk_y is None or abs(gk_y) <= GK_CENTRAL_Y:
        return "TR" if shooter_y <= 0 else "TL"
    if gk_y > GK_CENTRAL_Y:
        return "BL" if shooter_y > 0 else "BR"
    return "TL" if shooter_y > 0 else "TR"


def _is_home(player: dict) -> bool:
    return str(player.get("teamCode", "")).lower() == "home"


def _ball_holder_side(game_state: dict, team_id: int) -> str:
    """'us', 'them', 'free', or 'unknown'.

    'unknown' when the holder is claimed but cannot be attributed to one team
    (agentId_0 is the goalkeeper of each side, so ids can collide). Rules that
    need certainty only fire on 'us' / 'them' / 'free'.
    """
    ball = game_state.get("ball", {}) or {}
    holder_id = ball.get("possessionAgentId")
    if not holder_id:
        return "free"
    players = game_state.get("players", []) or []
    ours = [p for p in players if p.get("agentId") == holder_id and _is_home(p) == (team_id == 0)]
    theirs = [p for p in players if p.get("agentId") == holder_id and _is_home(p) != (team_id == 0)]
    if ours and theirs:
        return "unknown"
    if ours:
        return "us"
    if theirs:
        return "them"
    return "unknown"


def _ball_owner_near(game_state: dict, team_id: int) -> str:
    """'us', 'them' or 'free' for the ball, resolving a shared agentId by distance to the ball.

    agentId_N exists once per team, so the id alone cannot name the holder; the
    candidate nearest the ball is the one holding it.
    """
    ball = game_state.get("ball", {}) or {}
    if ball.get("isFree") is True or not ball.get("possessionAgentId"):
        return "free"
    bp = (ball.get("position") or {})
    cands = [p for p in (game_state.get("players", []) or []) if p.get("agentId") == ball.get("possessionAgentId")]
    if not cands:
        return "free"
    def d(p):
        pp = p.get("position") or {}
        return math.hypot(float(pp.get("x", 0)) - float(bp.get("x", 0)), float(pp.get("y", 0)) - float(bp.get("y", 0)))
    holder = min(cands, key=d)
    return "us" if _is_home(holder) == (team_id == 0) else "them"


def observed_half_x(game_state: dict) -> float:
    """Return the global pitch half-length used by every local calculation."""
    return HALF_X


def _log_geometry(game_state: dict, team_id: int, player_id: int, position_label: str, log) -> None:
    """One line per tick with raw coordinates, to confirm the real pitch size from the logs."""
    try:
        pl = game_state.get("players", []) or []
        xs = [float((p.get("position") or {}).get("x", 0)) for p in pl]
        ys = [float((p.get("position") or {}).get("y", 0)) for p in pl]
        me = next((p for p in pl if _player_idx_of(p) == player_id and _is_home(p) == (team_id == 0)), {})
        mp = me.get("position") or {}
        bp = (game_state.get("ball") or {}).get("position") or {}
        log.info(f"{position_label} geometry: me=({mp.get('x')},{mp.get('y')}) ball=({bp.get('x')},{bp.get('y')}) "
                 f"players x[{min(xs):.1f},{max(xs):.1f}] y[{min(ys):.1f},{max(ys):.1f}] half_x_est={observed_half_x(game_state):.1f}")
    except Exception:
        pass


def _dist_to_ball(game_state: dict, team_id: int, player_id: int) -> float | None:
    players = game_state.get("players", []) or []
    me = next((p for p in players if _player_idx_of(p) == player_id and _is_home(p) == (team_id == 0)), None)
    ball = (game_state.get("ball", {}) or {}).get("position")
    if not me or not ball:
        return None
    mp = me.get("position") or {}
    return math.hypot(float(mp.get("x", 0)) - float(ball.get("x", 0)), float(mp.get("y", 0)) - float(ball.get("y", 0)))


# Consecutive MOVE_TO commands per outfield player while the opponent has the
# ball. The model repeating MOVE_TO through a lost-ball phase is the failure
# seen in match 73c4ee60 (DEF 67 move_to, 0 press). Process-local by design.
_idle_move_streak: dict[int, int] = {}
IDLE_MOVE_LIMIT = 2
PRESS_RANGE = 20.0  # field units; within this range an outfield player presses

FORWARD_IDS = (3, 4)
SHOOTER_IDS = (1, 2, 3, 4)  # every outfield player may SHOOT; SHOOT goes through the evaluate_shot gate
SHOOT_FROM_ANYWHERE = True  # an outfield player holding the ball always tries to shoot (see _shoot_from_anywhere)
LONG_SHOT_POWER = 1.0  # shots from farther than LONG_SHOT_DISTANCE use full power
LONG_SHOT_DISTANCE = 4.0
# Forwards must stay at least this far into the opponent half (field units from
# the centre line). Direction comes from the side: HOME (team 0) attacks +x,
# AWAY (team 1) attacks -x.
FWD_MIN_ATTACK_X = 1.5  # for field x=±6.4, forwards stay at least x≥1.5 in attack


def attack_sign(game_state: dict, team_id: int) -> float:
    """+1.0 if this side attacks toward +x, -1.0 if toward -x."""
    _, opp_goal_x = get_goal_positions(game_state, team_id)
    return 1.0 if opp_goal_x > 0 else -1.0


PRESSURE_RADIUS = 1.0  # field units (pitch half-length 6.4); an outfield opponent this close counts as pressing


def _holds_ball(game_state: dict, team_id: int, player_id: int) -> bool:
    """True when our player `player_id` holds the ball.

    agentId_N exists once per team (both goalkeepers are agentId_0), so the id alone cannot
    name the holder: of the players carrying that id, the one nearest the ball holds it.
    """
    ball = game_state.get("ball", {}) or {}
    holder_id = ball.get("possessionAgentId")
    if not holder_id or ball.get("isFree") is True:
        return False
    cands = [p for p in game_state.get("players", []) or [] if p.get("agentId") == holder_id]
    if not cands:
        return False
    bp = ball.get("position") or {}
    bx, by = float(bp.get("x", 0.0)), float(bp.get("y", 0.0))
    holder = min(cands, key=lambda p: math.hypot(float((p.get("position") or {}).get("x", 0.0)) - bx,
                                                  float((p.get("position") or {}).get("y", 0.0)) - by))
    return _is_home(holder) == (team_id == 0) and _player_idx_of(holder) == player_id


def _under_pressure(game_state: dict, team_id: int, player_id: int) -> bool:
    me = next((p for p in game_state.get("players", []) or []
               if _player_idx_of(p) == player_id and _is_home(p) == (team_id == 0)), None)
    if not me:
        return False
    mp = me.get("position") or {}
    for p in game_state.get("players", []) or []:
        # The opposing goalkeeper never presses; near their goal it is always close.
        if _is_home(p) == (team_id == 0) or _player_idx_of(p) == 0:
            continue
        op = p.get("position") or {}
        if math.hypot(float(op.get("x", 0)) - float(mp.get("x", 0)), float(op.get("y", 0)) - float(mp.get("y", 0))) <= PRESSURE_RADIUS:
            return True
    return False


def _gk_has_ball(game_state: dict, team_id: int) -> bool:
    """Return whether our goalkeeper currently controls the ball."""
    return _holds_ball(game_state, team_id, 0)


def _defender_support_position(game_state: dict, team_id: int) -> dict:
    """Choose an advanced, laterally open passing point for DEF from GK."""
    players = game_state.get("players", []) or []
    gk = next((p for p in players
               if _is_home(p) == (team_id == 0) and _player_idx_of(p) == 0), None)
    defender = next((p for p in players
                     if _is_home(p) == (team_id == 0) and _player_idx_of(p) == 1), None)
    gk_pos = (gk or {}).get("position") or {"x": 0, "y": 0}
    defender_pos = (defender or {}).get("position") or {"x": 0, "y": 0}
    sign = attack_sign(game_state, team_id)
    my_goal_x, opp_goal_x = get_goal_positions(game_state, team_id)
    target_x = float(gk_pos.get("x", my_goal_x)) + sign * 2.0
    if sign > 0:
        target_x = min(target_x, opp_goal_x - 1.5)
    else:
        target_x = max(target_x, opp_goal_x + 1.5)
    target_x = max(_MIN_X + 1.0, min(_MAX_X - 1.0, target_x))

    opponents = [p for p in players if _is_home(p) != (team_id == 0)]
    candidates = [float(defender_pos.get("y", 0)), -2.0, -1.0, 0.0, 1.0, 2.0]
    best_y = max(candidates, key=lambda y: min(
        (math.hypot(target_x - float((opp.get("position") or {}).get("x", 0)),
                    y - float((opp.get("position") or {}).get("y", 0))) for opp in opponents),
        default=99.0,
    ))
    return {"target_x": round(target_x, 1), "target_y": round(max(_MIN_Y + 0.5, min(_MAX_Y - 0.5, best_y)), 1), "sprint": False}


def _clamp_to_gk_zone(x: float, y: float, my_goal_x: float) -> tuple[float, float]:
    """Pull (x, y) inside the keeper zone: a circle of GK_ZONE_RADIUS around the goal-line centre,
    on the pitch side of the goal line."""
    sign = 1.0 if my_goal_x < 0 else -1.0  # direction from our goal into the pitch
    dx = max(0.0, (x - my_goal_x) * sign)
    dy = y
    d = math.hypot(dx, dy)
    if d > GK_ZONE_RADIUS:
        dx, dy = dx * GK_ZONE_RADIUS / d, dy * GK_ZONE_RADIUS / d
    return my_goal_x + sign * dx, dy


def _ball_in_gk_zone(game_state: dict, team_id: int) -> bool:
    my_goal_x, _ = get_goal_positions(game_state, team_id)
    bp = (game_state.get("ball") or {}).get("position") or {}
    cx, cy = _clamp_to_gk_zone(float(bp.get("x", 0.0)), float(bp.get("y", 0.0)), my_goal_x)
    return math.hypot(cx - float(bp.get("x", 0.0)), cy - float(bp.get("y", 0.0))) < 0.05


def _gk_intercept_if_needed(game_state: dict, team_id: int, player_id: int, log) -> dict | None:
    """Deterministic GK interception: if ball is free, moving toward goal, and within 15 units, return INTERCEPT immediately."""
    if player_id != 0:
        return None
    ball = game_state.get("ball", {}) or {}
    if not ball.get("isFree"):
        return None
    ball_pos = ball.get("position") or {"x": 0, "y": 0}
    ball_vel = ball.get("velocity") or {"x": 0, "y": 0}
    my_goal_x, _ = get_goal_positions(game_state, team_id)
    players = game_state.get("players", []) or []
    gk = next((p for p in players if _is_home(p) == (team_id == 0) and _player_idx_of(p) == 0), None)
    if not gk:
        return None
    gk_pos = gk.get("position") or {"x": my_goal_x, "y": 0}
    ball_to_gk = math.hypot(float(ball_pos.get("x", 0)) - float(gk_pos.get("x", 0)),
                             float(ball_pos.get("y", 0)) - float(gk_pos.get("y", 0)))
    if ball_to_gk > 15.0 or not _ball_in_gk_zone(game_state, team_id):
        return None  # never leave the goal zone to chase a ball
    ball_vx = float(ball_vel.get("x", 0))
    toward_goal = (ball_vx * (float(ball_pos.get("x", 0)) - my_goal_x)) < 0
    if not toward_goal:
        return None
    log.info(f"GK deterministic INTERCEPT: ball free, dist={ball_to_gk:.1f}, moving toward goal")
    return {
        "teamId": team_id,
        "playerId": 0,
        "commandType": "INTERCEPT",
        "parameters": {"aggressive": True},
        "duration": 0
    }


def _best_pass_target(game_state: dict, team_id: int, player_id: int):
    """Most advanced teammate (DEF/MID/FWD), excluding self and the goalkeeper."""
    sign = attack_sign(game_state, team_id)
    best, best_x = None, None
    for p in game_state.get("players", []) or []:
        idx = _player_idx_of(p)
        if idx is None or idx in (0, player_id) or _is_home(p) != (team_id == 0):
            continue
        x = float((p.get("position") or {}).get("x", 0)) * sign
        if best_x is None or x > best_x:
            best, best_x = idx, x
    return best


def _safe_pass_target(game_state: dict, team_id: int, player_id: int):
    """Choose a forward outlet with space, not merely the nearest teammate."""
    players = game_state.get("players", []) or []
    me = next((p for p in players if _is_home(p) == (team_id == 0) and _player_idx_of(p) == player_id), None)
    if not me:
        return _best_pass_target(game_state, team_id, player_id)
    mp = me.get("position") or {}
    sign = attack_sign(game_state, team_id)
    candidates = []
    opponents = [o for o in players if _is_home(o) != (team_id == 0)]
    for teammate in players:
        idx = _player_idx_of(teammate)
        if idx in (None, 0, player_id) or _is_home(teammate) != (team_id == 0):
            continue
        tp = teammate.get("position") or {}
        pressure = min((math.hypot(float((o.get("position") or {}).get("x", 0)) - float(tp.get("x", 0)),
                                    float((o.get("position") or {}).get("y", 0)) - float(tp.get("y", 0)))
                        for o in opponents), default=99.0)
        forward_progress = float(tp.get("x", 0)) * sign - float(mp.get("x", 0)) * sign
        candidates.append((pressure + forward_progress * 0.5, idx))
    return max(candidates)[1] if candidates else _best_pass_target(game_state, team_id, player_id)


GK_SAFE_PASS = 0.5  # minimum success_probability for a distribution to count as safe


GK_CROWD_RADIUS = 3.0  # opponents within this distance of the centre of our goal line count as crowding it
GK_SHOOT_WHEN_CROWDED = True  # False: fall back to a long KICK to the farthest outlet (no SHOOT from the keeper)
GK_CROWD_COUNT = 2     # two or more opponents -> the keeper must clear long; with 0-1 the normal distribution applies


def _opponents_near_own_goal(game_state: dict, team_id: int) -> int:
    """Opposing outfield players within GK_CROWD_RADIUS of the centre of our goal line."""
    my_goal_x, _ = get_goal_positions(game_state, team_id)
    count = 0
    for p in game_state.get("players", []) or []:
        # The opposing goalkeeper is excluded: it never crowds our goal.
        if _is_home(p) == (team_id == 0) or _player_idx_of(p) == 0:
            continue
        pos = p.get("position") or {}
        if math.hypot(float(pos.get("x", 0.0)) - my_goal_x, float(pos.get("y", 0.0))) <= GK_CROWD_RADIUS:
            count += 1
    return count


def _gk_distribution_plan(game_state: dict, team_id: int, requested_target=None) -> tuple[int, str]:
    """Return (target_player_id, method) for a GK holding the ball.

    Outlets are MID/FWD, plus DEF only when it is farther from our goal than the GK.
    - A safe outlet exists (success_probability >= GK_SAFE_PASS): use the model's
      choice if it is safe, else the safest one. THROW, or KICK when an opponent presses.
    - No safe outlet: KICK as far as possible towards the outlet where the ball is
      most likely to be picked up (distance weighted by 1 - interception risk).
    """
    players = game_state.get("players", []) or []
    sign = attack_sign(game_state, team_id)
    my_goal_x, _ = get_goal_positions(game_state, team_id)
    gk = next((p for p in players
               if _is_home(p) == (team_id == 0) and _player_idx_of(p) == 0), None)

    def goal_distance(player: dict) -> float:
        x = float((player.get("position") or {}).get("x", my_goal_x))
        return (x - my_goal_x) * sign

    outlets = {2, 3, 4}
    defender = next((p for p in players
                     if _is_home(p) == (team_id == 0) and _player_idx_of(p) == 1), None)
    # DEF is safe only when it is farther from our goal than GK.
    if defender and gk and goal_distance(defender) > goal_distance(gk):
        outlets.add(1)
    options = [o for o in direct_pass_options(game_state, team_id, 0) if o["player_id"] in outlets]
    if not options:
        return 2, "KICK"

    # STRICT RULE (when GK_SHOOT_WHEN_CROWDED is off): crowded goal -> never distribute short. A short
    # outlet is just recycled back into the crowd and the team gets stuck in front of its goal.
    # KICK as far upfield as possible, at the outlet farthest from our goal.
    if not GK_SHOOT_WHEN_CROWDED and _opponents_near_own_goal(game_state, team_id) >= GK_CROWD_COUNT:
        by_id = {p_idx: p for p in players if _is_home(p) == (team_id == 0)
                 and (p_idx := _player_idx_of(p)) is not None}
        far = [o for o in options if o["player_id"] in (2, 3, 4) and o["player_id"] in by_id] or options
        chosen = max(far, key=lambda o: (goal_distance(by_id[o["player_id"]]) if o["player_id"] in by_id else 0.0,
                                         1.0 - o["interception_risk"]))
        return chosen["player_id"], "KICK"

    safe = [o for o in options if o["success_probability"] >= GK_SAFE_PASS]
    if safe:
        chosen = next((o for o in safe if o["player_id"] == requested_target),
                      max(safe, key=lambda o: o["success_probability"]))
        method = "KICK" if _under_pressure(game_state, team_id, 0) else "THROW"
        return chosen["player_id"], method
    chosen = max(options, key=lambda o: o["distance"] * (1.0 - o["interception_risk"]))
    return chosen["player_id"], "KICK"


def _low_stamina_must_pass(cmd: dict, game_state: dict, team_id: int, player_id: int,
                           position_label: str, log) -> None:
    """Prevent a tired ball carrier from dribbling while an opponent closes."""
    if SHOOT_FROM_ANYWHERE and cmd.get("commandType") == "SHOOT":
        return
    if player_id == 0 or cmd.get("commandType") == "PASS" or not _holds_ball(game_state, team_id, player_id):
        return
    player = next((p for p in game_state.get("players", []) or []
                   if _is_home(p) == (team_id == 0) and _player_idx_of(p) == player_id), None)
    stamina = float((player or {}).get("stamina", 1.0))
    if stamina > 0.35 or not _under_pressure(game_state, team_id, player_id):
        return
    target = _safe_pass_target(game_state, team_id, player_id)
    if target is None:
        return
    log.info(f"{position_label} low stamina {stamina:.2f} under pressure -> PASS to {target}")
    cmd["commandType"] = "PASS"
    cmd["parameters"] = {"target_player_id": target, "type": "GROUND"}
    cmd["duration"] = 0


GOOD_SHOT_DISTANCE = 5.0
GOOD_SHOT_PROBABILITY = 0.45


def _good_shot_position(game_state: dict, team_id: int, player_id: int) -> tuple[bool, dict]:
    """(is a high-quality scoring position, shot evaluation) for a ball-carrying forward."""
    evaluation = direct_evaluate_shot(game_state, team_id, player_id)
    distance = float(evaluation.get("distance_to_goal", 999.0))
    probability = float(evaluation.get("success_probability", 0.0))
    return distance <= GOOD_SHOT_DISTANCE and probability >= GOOD_SHOT_PROBABILITY, evaluation


def _pressed_forward_must_pass(cmd: dict, game_state: dict, team_id: int, player_id: int, position_label: str, log) -> None:
    """A forward holding the ball under pressure passes instead of moving or shooting.

    Never overrides a shot that is worth taking: not from a good scoring position,
    and not when the shot is at least as likely to succeed as the best pass.
    """
    if SHOOT_FROM_ANYWHERE and cmd.get("commandType") == "SHOOT":
        return
    if player_id not in FORWARD_IDS or cmd.get("commandType") == "PASS":
        return
    if not _holds_ball(game_state, team_id, player_id) or not _under_pressure(game_state, team_id, player_id):
        return
    good_shot, evaluation = _good_shot_position(game_state, team_id, player_id)
    if good_shot:
        return
    if cmd.get("commandType") == "SHOOT":
        shot_p = float(evaluation.get("success_probability", 0.0))
        best_pass_p = max((o["success_probability"] for o in direct_pass_options(game_state, team_id, player_id)), default=0.0)
        if shot_p >= best_pass_p:
            log.info(f"{position_label} pressed but SHOOT kept: shot {shot_p:.2f} >= best pass {best_pass_p:.2f}")
            return
    target = _best_pass_target(game_state, team_id, player_id)
    if target is None:
        return
    log.info(f"{position_label} holds ball under pressure, {cmd.get('commandType')} -> PASS to {target}")
    cmd["commandType"] = "PASS"
    cmd["parameters"] = {"target_player_id": target, "type": "GROUND"}
    cmd["duration"] = 0


def _defender_clear_forward(cmd: dict, game_state: dict, team_id: int, player_id: int,
                            position_label: str, log) -> None:
    """A defender holding the ball sends it upfield instead of retreating or recycling.

    DEF has no SHOOT, so the clearance is a PASS. Anything other than a forward PASS
    (MOVE_TO towards our goal, MARK, a pass to the GK or to a teammate closer to our
    own goal than the defender) becomes a PASS to the best MID/FWD outlet: the safest
    one if any has success_probability >= 0.5, else a long AERIAL to the outlet most
    likely to be picked up (distance weighted by 1 - interception risk).
    """
    if SHOOT_FROM_ANYWHERE and cmd.get("commandType") == "SHOOT":
        return
    if position_label.upper() != "DEF" or not _holds_ball(game_state, team_id, player_id):
        return
    players = game_state.get("players", []) or []
    sign = attack_sign(game_state, team_id)
    me = _player_by_index(players, team_id, player_id, want_same_team=True) or {}
    my_x = float((me.get("position") or {}).get("x", 0.0))

    def x_of(idx) -> float | None:
        mate = _player_by_index(players, team_id, idx, want_same_team=True)
        return float((mate.get("position") or {}).get("x", 0.0)) if mate else None

    if cmd.get("commandType") == "PASS":
        target = cmd.get("parameters", {}).get("target_player_id")
        tx = x_of(target) if target is not None else None
        if target not in (None, 0) and tx is not None and (tx - my_x) * sign > 0:
            return  # already a forward pass

    options = [o for o in direct_pass_options(game_state, team_id, player_id)
               if o["player_id"] in (2, 3, 4) and (x_of(o["player_id"]) is not None)
               and (x_of(o["player_id"]) - my_x) * sign > 0]
    if not options:
        return
    safe = [o for o in options if o["success_probability"] >= GK_SAFE_PASS]
    if safe:
        chosen = max(safe, key=lambda o: (o["success_probability"], (x_of(o["player_id"]) - my_x) * sign))
        pass_type = chosen["recommended_type"]
    else:
        chosen = max(options, key=lambda o: o["distance"] * (1.0 - o["interception_risk"]))
        pass_type = "AERIAL"
    log.info(f"{position_label} holds ball, {cmd.get('commandType')} -> forward {pass_type} PASS to {chosen['player_id']} "
             f"(p={chosen['success_probability']:.2f})")
    cmd["commandType"] = "PASS"
    cmd["parameters"] = {"target_player_id": chosen["player_id"], "type": pass_type}
    cmd["duration"] = 0


def _shoot_from_anywhere(cmd: dict, game_state: dict, team_id: int, player_id: int,
                         position_label: str, log) -> None:
    """Any outfield player holding the ball shoots at goal, from any position.

    Replaces whatever the model chose (MOVE_TO, PASS, ...). The aim goes to the corner
    away from the opposing goalkeeper; shots from farther than LONG_SHOT_DISTANCE use
    full power so a long shot actually reaches the goal. The pitch is only
    12.8 x 7.0 units, so even a shot from our own half is in range.
    """
    if not SHOOT_FROM_ANYWHERE or player_id not in SHOOTER_IDS:
        return
    if not _holds_ball(game_state, team_id, player_id):
        return
    evaluation = direct_evaluate_shot(game_state, team_id, player_id)
    if "error" in evaluation:
        return
    distance = float(evaluation.get("distance_to_goal", 0.0))
    power = LONG_SHOT_POWER if distance > LONG_SHOT_DISTANCE else float(evaluation.get("recommended_power", 0.7))
    shooter = _player_by_index(game_state.get("players", []) or [], team_id, player_id, True) or {}
    shooter_y = float((shooter.get("position") or {}).get("y", 0.0))
    goalkeeper = _player_by_index(game_state.get("players", []) or [], team_id, 0, False)
    gk_y = float((goalkeeper.get("position") or {}).get("y", 0.0)) if goalkeeper else None
    if cmd.get("commandType") != "SHOOT":
        log.info(f"{position_label} holds ball, {cmd.get('commandType')} -> SHOOT "
                 f"(dist={distance:.1f} p={evaluation.get('success_probability')} power={power:.2f})")
    cmd["commandType"] = "SHOOT"
    cmd["parameters"] = {"aim_location": _aim_for_open_goal(shooter_y, gk_y), "power": power}
    cmd["duration"] = 0


def _gk_shoot_when_crowded(cmd: dict, game_state: dict, team_id: int, player_id: int,
                           position_label: str, log) -> None:
    """STRICT RULE: GK holding the ball with GK_CROWD_COUNT+ opponents near our goal SHOOTs at the
    opponent goal (full power, corner away from their keeper) instead of distributing.

    Any command the model chose (GK_DISTRIBUTE, MOVE_TO, ...) is replaced. With fewer opponents a
    model SHOOT is turned back into GK_DISTRIBUTE by the normal keeper rule.
    """
    if player_id != 0 or not GK_SHOOT_WHEN_CROWDED or not _holds_ball(game_state, team_id, 0):
        return
    crowd = _opponents_near_own_goal(game_state, team_id)
    if crowd < GK_CROWD_COUNT:
        return
    players = game_state.get("players", []) or []
    me = _player_by_index(players, team_id, 0, True) or {}
    opp_gk = _player_by_index(players, team_id, 0, False)
    gk_y = float((opp_gk.get("position") or {}).get("y", 0.0)) if opp_gk else None
    aim = _aim_for_open_goal(float((me.get("position") or {}).get("y", 0.0)), gk_y)
    if cmd.get("commandType") != "SHOOT":
        log.info(f"{position_label} holds ball, {crowd} opponents near our goal, {cmd.get('commandType')} -> SHOOT {aim} power={LONG_SHOT_POWER}")
    cmd["commandType"] = "SHOOT"
    cmd["parameters"] = {"aim_location": aim, "power": LONG_SHOT_POWER}
    cmd["duration"] = 0


def _forward_good_position_shoot(cmd: dict, game_state: dict, team_id: int, player_id: int,
                                 position_label: str, log) -> None:
    """Prefer a shot when a forward owns the ball in a high-quality scoring position."""
    if player_id not in FORWARD_IDS or not _holds_ball(game_state, team_id, player_id):
        return
    good_shot, evaluation = _good_shot_position(game_state, team_id, player_id)
    if not good_shot:
        return
    distance = float(evaluation.get("distance_to_goal", 999.0))
    probability = float(evaluation.get("success_probability", 0.0))
    shooter = _player_by_index(game_state.get("players", []) or [], team_id, player_id, True) or {}
    shooter_y = float((shooter.get("position") or {}).get("y", 0.0))
    goalkeeper = _player_by_index(game_state.get("players", []) or [], team_id, 0, False)
    gk_y = float((goalkeeper.get("position") or {}).get("y", 0.0)) if goalkeeper else None
    aim = _aim_for_open_goal(shooter_y, gk_y)
    if cmd.get("commandType") != "SHOOT":
        log.info(f"{position_label} good scoring position dist={distance:.1f} probability={probability:.2f} -> SHOOT")
    cmd["commandType"] = "SHOOT"
    cmd["parameters"] = {
        "aim_location": aim,
        "power": float(evaluation.get("optimal_shot_power", evaluation.get("recommended_power", 0.7))),
    }
    cmd["duration"] = 0


def _forward_into_attack(cmd: dict, game_state: dict, team_id: int, player_id: int, position_label: str, log) -> None:
    """Keep a forward's MOVE_TO target on the opponent side of midfield.

    Match 7f7811a5: FWD1 aimed at x=-10 in 48 of 51 moves, i.e. in its own
    half. The lateral position (y) is left to the model; only depth is fixed.
    """
    if player_id not in FORWARD_IDS or cmd.get("commandType") != "MOVE_TO":
        return
    params = cmd.get("parameters", {})
    if "target_x" not in params:
        return
    sign = attack_sign(game_state, team_id)
    x = float(params["target_x"])
    if x * sign < FWD_MIN_ATTACK_X:
        params["target_x"] = FWD_MIN_ATTACK_X * sign
        log.info(f"{position_label} forward MOVE_TO x {x} -> {params['target_x']} (attack sign {sign:+.0f})")
    if "target_y" in params:
        y = float(params["target_y"])
        clamped_y = max(-2.0, min(2.0, y))
        if clamped_y != y:
            params["target_y"] = clamped_y
            log.info(f"{position_label} forward MOVE_TO y {y} -> {clamped_y} (central attacking corridor)")


def enforce_position(commands: list[dict], position_label: str, log) -> list[dict]:
    """Drop any command outside this position's own command set."""
    allowed = set(POSITION_COMMANDS.get(position_label.upper(), []))
    if not allowed:
        return commands
    kept = []
    for cmd in commands:
        if cmd.get("commandType") in allowed:
            kept.append(cmd)
        else:
            log.warn(f"{position_label} command {cmd.get('commandType')} not in its range; dropped")
    return kept


def adjust_commands(commands: list[dict], game_state: dict, team_id: int, player_id: int, position_label: str, log) -> list[dict]:
    """Deterministic safety rules applied to every command before it is sent.

    - SHOOT: aim at the corner away from the opposing goalkeeper instead of the
      model's default CENTER, which the keeper can save or the ball can hit the bar from.
    - GK with the ball within GK_CATCH_RANGE and not ours: PRESS_BALL (opponent holds) or INTERCEPT (loose).
    - GK MOVE_TO: stand within GK_MAX_DEPTH of its own goal line, y tracking the ball.
    - GK_DISTRIBUTE: method is always THROW or KICK.
    - GK holding the ball itself: always GK_DISTRIBUTE to DEF (player 1); no run-with-ball.
    - Outfield player near a loose or opponent-held ball that repeats MOVE_TO
      IDLE_MOVE_LIMIT times in a row: PRESS_BALL instead.
    """
    players = game_state.get("players", []) or []
    holder_side = _ball_holder_side(game_state, team_id)
    gk_has_ball = _gk_has_ball(game_state, team_id)
    for cmd in commands:
        ctype = cmd.get("commandType")
        params = cmd.setdefault("parameters", {})
        _gk_shoot_when_crowded(cmd, game_state, team_id, player_id, position_label, log)
        _shoot_from_anywhere(cmd, game_state, team_id, player_id, position_label, log)
        _forward_good_position_shoot(cmd, game_state, team_id, player_id, position_label, log)
        ctype = cmd.get("commandType")
        params = cmd.setdefault("parameters", {})
        if position_label.upper() == "DEF" and gk_has_ball and not _holds_ball(game_state, team_id, player_id):
            support = _defender_support_position(game_state, team_id)
            if ctype != "MOVE_TO" or params != support:
                log.info(f"DEF leaves goal to support GK at {support}")
            cmd["commandType"] = ctype = "MOVE_TO"
            cmd["parameters"] = params = support
            cmd["duration"] = 0
        _defender_clear_forward(cmd, game_state, team_id, player_id, position_label, log)
        _forward_into_attack(cmd, game_state, team_id, player_id, position_label, log)
        _pressed_forward_must_pass(cmd, game_state, team_id, player_id, position_label, log)
        _low_stamina_must_pass(cmd, game_state, team_id, player_id, position_label, log)
        ctype = cmd.get("commandType")
        params = cmd.setdefault("parameters", {})
        gk_crowd_shot = (player_id == 0 and ctype == "SHOOT" and GK_SHOOT_WHEN_CROWDED
                         and _opponents_near_own_goal(game_state, team_id) >= GK_CROWD_COUNT)
        if player_id == 0 and ctype != "GK_DISTRIBUTE" and not gk_crowd_shot and _holds_ball(game_state, team_id, 0):
            log.info(f"{position_label} holds ball, {ctype} -> GK_DISTRIBUTE to DEF")
            cmd["commandType"] = "GK_DISTRIBUTE"
            cmd["parameters"] = {"target_player_id": 1, "method": "THROW"}
            cmd["duration"] = 0
            ctype = "GK_DISTRIBUTE"
            params = cmd["parameters"]
        if player_id == 0 and ctype == "GK_DISTRIBUTE":
            requested_target = params.get("target_player_id")
            safe_target, method = _gk_distribution_plan(game_state, team_id, requested_target)
            if requested_target != safe_target:
                log.info(f"GK distribution target {requested_target} -> outlet {safe_target}")
            log.info(f"GK distribution: target={safe_target} method={method}"
                     + (f" (crowd: {_opponents_near_own_goal(game_state, team_id)} opponents near our goal)"
                        if _opponents_near_own_goal(game_state, team_id) >= GK_CROWD_COUNT else ""))
            params["target_player_id"] = safe_target
            params["method"] = method
        if player_id != 0 and ctype == "MOVE_TO" and holder_side in ("them", "free"):
            dist = _dist_to_ball(game_state, team_id, player_id)
            if dist is not None and dist <= PRESS_RANGE:
                streak = _idle_move_streak.get(player_id, 0) + 1
                if streak >= IDLE_MOVE_LIMIT:
                    log.info(f"{position_label} MOVE_TO x{streak} with ball {holder_side} at {dist:.1f} -> PRESS_BALL")
                    cmd["commandType"] = "PRESS_BALL"
                    cmd["parameters"] = {"intensity": 0.7}
                    cmd["duration"] = 3
                    _idle_move_streak[player_id] = 0
                    ctype = "PRESS_BALL"
                    params = cmd["parameters"]
                else:
                    _idle_move_streak[player_id] = streak
            else:
                _idle_move_streak[player_id] = 0
        elif player_id != 0 and ctype != "MOVE_TO":
            _idle_move_streak[player_id] = 0
        if ctype == "SHOOT":
            shooter = _player_by_index(players, team_id, player_id, want_same_team=True) or {}
            shooter_y = float((shooter.get("position") or {}).get("y", 0.0))
            opp_gk = _player_by_index(players, team_id, 0, want_same_team=False)
            gk_y = float((opp_gk.get("position") or {}).get("y", 0.0)) if opp_gk else None
            old = params.get("aim_location")
            params["aim_location"] = _aim_for_open_goal(shooter_y, gk_y)
            if old != params["aim_location"]:
                log.info(f"{position_label} SHOOT aim {old} -> {params['aim_location']} (gk_y={gk_y}, shooter_y={shooter_y})")
        if ctype == "GK_DISTRIBUTE" and params.get("method") not in ("THROW", "KICK"):
            # The model sometimes copies a PASS type ("GROUND"); the engine only knows THROW/KICK.
            log.info(f"{position_label} GK_DISTRIBUTE method {params.get('method')!r} -> THROW")
            params["method"] = "THROW"
        if player_id == 0 and ctype in ("MOVE_TO", "SET_STANCE", "CLEAR_OVERRIDE"):
            # Ball within reach of the keeper and not ours: go for it instead of waiting on the line.
            dist = _dist_to_ball(game_state, team_id, 0)
            poss = _ball_owner_near(game_state, team_id)
            catch_range = max(GK_CATCH_MIN, GK_CATCH_FRACTION * observed_half_x(game_state))
            if dist is not None and dist <= catch_range and poss in ("them", "free") and _ball_in_gk_zone(game_state, team_id):
                if poss == "them":
                    cmd["commandType"] = ctype = "PRESS_BALL"
                    cmd["parameters"] = params = {"intensity": 1.0}
                else:
                    cmd["commandType"] = ctype = "INTERCEPT"
                    cmd["parameters"] = params = {"aggressive": True}
                cmd["duration"] = 0
                log.info(f"{position_label} ball {poss} at {dist:.1f} -> {ctype}")
        if ctype == "MOVE_TO" and player_id == 0:
            my_goal_x, _ = get_goal_positions(game_state, team_id)
            ball = (game_state.get("ball") or {}).get("position") or {}
            x = float(params.get("target_x", my_goal_x))
            # Keeper stays inside the goal zone (GK_ZONE_RADIUS from the goal-line centre), on the arc
            # towards the ball. The model's target is only used for depth (sweeping a little).
            # The model's own y is honoured (clamped to GK_MAX_Y); the ball-tracking arc is the default.
            model_y = params.get("target_y")
            wanted_y = float(model_y) if isinstance(model_y, (int, float)) else float(ball.get("y", 0.0)) * GK_TRACK_Y
            new_y = max(-GK_MAX_Y, min(GK_MAX_Y, wanted_y))
            new_x, new_y = _clamp_to_gk_zone(x, new_y, my_goal_x)
            if (new_x, new_y) != (x, params.get("target_y")):
                log.info(f"{position_label} GK MOVE_TO ({x}, {params.get('target_y')}) -> ({new_x:.1f}, {new_y:.1f})")
            params["target_x"] = new_x
            params["target_y"] = new_y
        if player_id == 0 and not gk_has_ball:
            # A goalkeeper must return to the goal area after losing possession.
            # Only keep an emergency challenge when the ball is immediately nearby.
            ball = game_state.get("ball", {}) or {}
            possession = _ball_owner_near(game_state, team_id)
            ball_dist = _dist_to_ball(game_state, team_id, 0)
            catch_range = max(GK_CATCH_MIN, GK_CATCH_FRACTION * observed_half_x(game_state))
            emergency_challenge = (
                ctype in ("INTERCEPT", "PRESS_BALL")
                and possession in ("free", "them")
                and ball_dist is not None
                and ball_dist <= catch_range
                and _ball_in_gk_zone(game_state, team_id)
            )
            if not emergency_challenge and ctype != "MOVE_TO":
                # A MOVE_TO is already clamped into the goal zone above, so the keeper may roam
                # inside it; anything else (MARK, PASS, stance...) sends it back to its post.
                my_goal_x, _ = get_goal_positions(game_state, team_id)
                sign = attack_sign(game_state, team_id)
                ball_pos = ball.get("position") or {}
                return_x = my_goal_x + sign * min(0.5, GK_MAX_DEPTH)
                return_y = max(-GK_MAX_Y, min(GK_MAX_Y, float(ball_pos.get("y", 0.0)) * GK_TRACK_Y))
                log.info(f"GK has no ball, returning to goal area at ({return_x:.1f}, {return_y:.1f})")
                cmd["commandType"] = "MOVE_TO"
                cmd["parameters"] = {
                    "target_x": return_x,
                    "target_y": return_y,
                    "sprint": True,
                }
                cmd["duration"] = 0
    return commands


def _limit_to_one_command(commands: list[dict], log, position_label: str, source: str) -> list[dict]:
    if len(commands) > 1:
        log.warn(f"{position_label} produced {len(commands)} commands from {source}; keeping only the first command")
    return commands[:1]


# --- Gateway session --------------------------------------------------------
# One MCP session stays open across ticks: opening one cost ~0.6 s every tick,
# while a call on an open session takes ~0.25 s. A failed call drops the session
# and reopens it once. Every call has a timeout so a stalled Gateway can never
# hold a tick (one tick once took 383 s with no timeout).
GATEWAY_CALL_TIMEOUT_S = float(os.environ.get("GATEWAY_CALL_TIMEOUT_S", "2.5"))
TICK_DEADLINE_S = float(os.environ.get("TICK_DEADLINE_S", "4.0"))
_MCP_LOCK = threading.Lock()
_MCP_UP = False
_TICK_POOL = ThreadPoolExecutor(max_workers=4)


def ensure_mcp(mcp_client, log) -> bool:
    """Open the Gateway session if it is not open. Returns True when usable."""
    global _MCP_UP
    if mcp_client is None:
        return False
    with _MCP_LOCK:
        if _MCP_UP:
            return True
        try:
            started = time.monotonic()
            mcp_client.start()
            _MCP_UP = True
            log.info(f"gateway session opened in {(time.monotonic() - started) * 1000:.0f}ms")
        except Exception as e:
            log.warn(f"gateway session failed to open: {e}")
            try:
                mcp_client.stop(None, None, None)
            except Exception:
                pass
            return False
    return True


def reset_mcp(mcp_client, log) -> None:
    global _MCP_UP
    with _MCP_LOCK:
        _MCP_UP = False
        try:
            mcp_client.stop(None, None, None)
        except Exception:
            pass


def gateway_call(mcp_client, tool_key: str, args: dict, log, label: str):
    """Call one Gateway tool on the open session; reconnect and retry once on failure.

    Returns the MCP result dict, or None when the tool is unavailable.
    """
    for attempt in (1, 2):
        if not ensure_mcp(mcp_client, log):
            return None
        try:
            result = mcp_client.call_tool_sync(
                tool_use_id=f"{tool_key}-{time.time_ns()}",
                name=GATEWAY_TOOLS[tool_key],
                arguments=args,
                read_timeout_seconds=timedelta(seconds=GATEWAY_CALL_TIMEOUT_S),
            )
            if isinstance(result, dict) and result.get("status") == "error":
                raise RuntimeError(str(result.get("content"))[:200])
            return result
        except Exception as e:
            log.warn(f"{label} gateway {tool_key} attempt {attempt} failed: {e}")
            reset_mcp(mcp_client, log)
    return None


EVAL_TOOL = "evaluate-shot___evaluate_shot"  # Gateway name
AIM_LOCATIONS = ("TL", "TR", "BL", "BR", "CENTER")

# Gateway analysis tools. The model calls them itself, but only the ones on its
# position's allow-list (shared_prompt.POSITION_ANALYSIS) are registered, each
# runs at most once per tick, and the handler supplies game_state/team_id/
# player_id so the model never copies the state into a tool call.
GATEWAY_TOOLS = {
    "evaluate_shot": "evaluate-shot___evaluate_shot",
    "calculate_pass_options": "calculate-pass-options___calculate_pass_options",
    "find_open_space": "find-open-space___find_open_space",
    "get_defensive_assignment": "get-defensive-assignment___get_defensive_assignment",
}
ANALYSIS_BY_POSITION = POSITION_ANALYSIS  # single source: shared_prompt
SPACE_ZONE = {"DEF": "defense", "MID": "midfield", "FWD1": "attack", "FWD2": "attack"}


def _tool_result_json(result, log, position_label: str):
    """Parse a Gateway MCP result into the Lambda's dict, or None on any failure."""
    if not isinstance(result, dict):
        return None
    if result.get("status") not in (None, "success"):
        log.warn(f"{position_label} evaluate_shot returned status {result.get('status')}")
        return None
    for item in result.get("content", []) or []:
        text = item.get("text") if isinstance(item, dict) else None
        if not text:
            continue
        try:
            data = json.loads(text)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("body"), str):
            try:
                data = json.loads(data["body"])
            except ValueError:
                pass
        if isinstance(data, dict):
            if "error" in data:
                log.warn(f"{position_label} evaluate_shot error: {data['error']}")
                return None
            return data
    return None


def call_evaluate_shot(mcp_client, game_state: dict, team_id: int, player_id: int, log, position_label: str):
    """Call the Gateway evaluate_shot tool directly (used when the model skipped it)."""
    if mcp_client is None:
        return None
    result = gateway_call(
        mcp_client, "evaluate_shot",
        {"game_state": game_state, "team_id": team_id, "player_id": player_id},
        log, position_label,
    )
    if result is None:
        return None
    return _tool_result_json(result, log, position_label)


def _unwrap_gateway_text(result):
    """Parsed value of a Gateway tool result. Lambda envelopes ({"body": "..."}) are unwrapped."""
    if not isinstance(result, dict):
        return None
    for item in result.get("content", []) or []:
        text = item.get("text") if isinstance(item, dict) else None
        if not text:
            continue
        try:
            data = json.loads(text)
        except ValueError:
            return text
        if isinstance(data, dict) and isinstance(data.get("body"), str):
            try:
                data = json.loads(data["body"])
            except ValueError:
                pass
        return data
    return None


def _call_analysis(mcp_client, name: str, args: dict, position_label: str, log):
    """One Gateway analysis call. Returns (name, parsed result or None, ms)."""
    started = time.monotonic()
    result = gateway_call(mcp_client, name, args, log, position_label)
    ms = (time.monotonic() - started) * 1000
    data = _unwrap_gateway_text(result) if result is not None else None
    if data is None or (isinstance(data, dict) and "error" in data):
        log.warn(f"{position_label} gateway {name} unusable after {ms:.0f}ms: {str(data)[:200]}")
        return name, None, ms
    log.info(f"{position_label} gateway {name} {ms:.0f}ms: {json.dumps(data, default=str)[:300]}")
    return name, data, ms


# The model writes its reasoning right after tool results (~90 tokens, ~0.5 s) and ignores
# the system prompt on this; the reminder sits where it starts writing.
REPLY_REMINDER = "\n\nNow reply with ONLY the JSON array for your one command. No <thinking>, no explanation."


class TickTools:
    """This tick's analysis tools for one position, plus what they returned."""

    def __init__(self, mcp_client, game_state, team_id, player_id, position_label, log):
        self.results: dict = {}      # tool name -> parsed result (usable results only)
        self.called: list = []       # tool names called this tick, in order
        self._mcp = mcp_client
        self._base = {"game_state": game_state, "team_id": team_id, "player_id": player_id}
        self._label = position_label
        self._log = log
        self._lock = threading.Lock()
        self._cache: dict = {}
        self.tools = self._build()

    def _run(self, name: str, extra: dict | None = None) -> str:
        with self._lock:
            if name in self._cache:
                return self._cache[name]
            self._cache[name] = "Already called this tick; use the earlier result and answer now."
            self.called.append(name)
        args = dict(self._base)
        args.update(extra or {})
        _, data, _ = _call_analysis(self._mcp, name, args, self._label, self._log)
        if data is None:
            text = "Unavailable; choose from the state summary alone."
        else:
            self.results[name] = data
            text = json.dumps(data, default=str)[:1500]
        text += REPLY_REMINDER
        with self._lock:
            self._cache[name] = "Already called this tick; result was: " + text
        return text

    def _make(self, name: str):
        """One zero-hidden-argument tool function for `name` (schema = its real params only)."""
        if name == "find_open_space":
            default_zone = SPACE_ZONE.get(self._label, "midfield")

            def find_open_space(zone: str = "") -> str:
                zone = zone if zone in ("attack", "midfield", "defense") else default_zone
                return self._run(name, {"zone": zone})
            return find_open_space

        def no_args() -> str:
            return self._run(name)
        return no_args

    def _build(self) -> list:
        allowed = ANALYSIS_BY_POSITION.get(self._label, [])
        if self._mcp is None or not allowed:
            return []
        return [
            tool(name=name, description=ANALYSIS_SPEC[name])(_rename(self._make(name), name))
            for name in allowed
        ]


def _rename(fn, name: str):
    fn.__name__ = name
    fn.__qualname__ = name
    return fn


def build_analysis_tools(mcp_client, game_state: dict, team_id: int, player_id: int,
                         position_label: str, log) -> TickTools:
    """Tools the model may call this tick: only this position's allow-list."""
    return TickTools(mcp_client, game_state, team_id, player_id, position_label, log)


COACH_MAX_MESSAGES = 5   # newest coach messages shown to the model
COACH_MAX_CHARS = 300    # per message; keeps the prompt (and latency) bounded


def coach_messages(game_state: dict) -> list[str]:
    """Latest coach instructions from gameState.teamChat as plain strings.

    The portal's entry format is not documented and the sample tick has an empty list,
    so accept plain strings as well as objects (message / text / content / msg / body),
    skip blanks, and keep only the newest COACH_MAX_MESSAGES.
    """
    chat = (game_state or {}).get("teamChat") or []
    if isinstance(chat, (str, dict)):
        chat = [chat]
    messages: list[str] = []
    for entry in chat:
        if isinstance(entry, dict):
            text = next((entry[k] for k in ("message", "text", "content", "msg", "body", "instruction")
                         if isinstance(entry.get(k), str)), None)
            if text is None:
                text = json.dumps(entry, default=str, separators=(",", ":"))
        else:
            text = str(entry) if entry is not None else ""
        text = " ".join(text.split())
        if text:
            messages.append(text[:COACH_MAX_CHARS])
    return messages[-COACH_MAX_MESSAGES:]


def tick_message(state_summary: str, team_id: int, player_id: int,
                 pass_options: list[dict] | None = None,
                 shot_evaluations: list[dict] | None = None,
                 open_spaces: list[dict] | None = None,
                 defensive_assignment: dict | None = None,
                 coach: list[str] | None = None) -> str:
    # The handler injects team_id/player_id into every tool call; the model needs neither.
    if not pass_options and not shot_evaluations and not open_spaces and not defensive_assignment and not coach:
        return state_summary
    parts = [state_summary]
    if coach:
        parts.append("COACH INSTRUCTIONS (live messages from the human coach, newest last; follow them "
                     "unless they break your hard limits):\n" + "\n".join(f"- {m}" for m in coach))
    if pass_options:
        parts.append("PASS OPTIONS FOR CURRENT PLAYER (direct calculation, current tick):\n" + json.dumps(
            pass_options, separators=(",", ":"), default=str
        ))
    if shot_evaluations:
        parts.append("SHOT EVALUATION FOR CURRENT PLAYER (direct calculation, current tick; close forwards also get optimal_shot_aim and optimal_shot_power):\n" + json.dumps(
            shot_evaluations, separators=(",", ":"), default=str
        ))
    if open_spaces:
        parts.append("OPEN SPACE FOR CURRENT PLAYER (direct calculation, current tick):\n" + json.dumps(
            open_spaces, separators=(",", ":"), default=str
        ))
    if defensive_assignment:
        parts.append("DEFENSIVE THREAT FOR CURRENT PLAYER (direct calculation, current tick):\n" + json.dumps(
            defensive_assignment, separators=(",", ":"), default=str
        ))
    return "\n".join(parts)


def fast_gk_command(game_state: dict, team_id: int, player_id: int,
                    pass_options: list[dict] | None = None) -> list[dict]:
    """Choose the goalkeeper action without a model or Gateway round trip."""
    players = game_state.get("players", []) or []
    ball = game_state.get("ball", {}) or {}
    ball_pos = ball.get("position") or {}
    my_goal_x, _ = get_goal_positions(game_state, team_id)
    distance = _dist_to_ball(game_state, team_id, player_id)
    owner = _ball_owner_near(game_state, team_id)
    catch_range = max(GK_CATCH_MIN, GK_CATCH_FRACTION * observed_half_x(game_state))
    shot = local_gk_evaluate_shot(game_state, team_id)

    if holder_is_me(ball, players, team_id, player_id):
        command = "GK_DISTRIBUTE"
        # KICK clears pressure better than the short THROW that was repeatedly intercepted.
        own_pass = [item for item in (pass_options or []) if item.get("passer_id") == player_id]
        target = own_pass[0].get("player_id") if own_pass else None
        if target is None:
            target = 1 if any(_player_idx_of(p) == 1 and _is_home(p) == (team_id == 0) for p in players) else 2
        parameters = {"target_player_id": target, "method": "KICK"}
    elif distance is not None and distance <= catch_range:
        if owner == "them":
            command = "PRESS_BALL"
            parameters = {"intensity": 1.0}
        else:
            command = "INTERCEPT"
            parameters = {"aggressive": True}
    elif shot["should_intercept"] and owner == "them":
        command = "INTERCEPT"
        parameters = {"aggressive": True}
    else:
        command = "MOVE_TO"
        parameters = {
            "target_x": my_goal_x + (3.0 if my_goal_x < 0 else -3.0),
            "target_y": max(-GK_MAX_Y, min(GK_MAX_Y, float(ball_pos.get("y", 0.0)) * GK_TRACK_Y)),
            "sprint": False,
        }
    return [{"commandType": command, "parameters": parameters, "duration": 0,
             "teamId": team_id, "playerId": player_id}]


def local_gk_evaluate_shot(game_state: dict, team_id: int) -> dict:
    """Small local GK equivalent of evaluate_shot; it never calls Gateway.

    The attacking Gateway tool evaluates whether a shooter should shoot. For a
    GK, the useful inverse is whether an opponent with the ball is close enough
    to goal that waiting is dangerous.
    """
    ball = game_state.get("ball", {}) or {}
    ball_pos = ball.get("position") or {}
    owner = _ball_owner_near(game_state, team_id)
    my_goal_x, _ = get_goal_positions(game_state, team_id)
    distance_to_goal = abs(float(ball_pos.get("x", my_goal_x)) - my_goal_x)
    gk_distance = _dist_to_ball(game_state, team_id, 0)
    should_intercept = (
        owner == "them"
        and distance_to_goal <= max(12.0, observed_half_x(game_state) * 0.35)
        and gk_distance is not None
        and gk_distance <= max(8.0, observed_half_x(game_state) * 0.18)
    )
    return {
        "should_intercept": should_intercept,
        "distance_to_goal": round(distance_to_goal, 1),
        "distance_to_gk": round(gk_distance, 1) if gk_distance is not None else None,
    }


def _shot_gate(commands: list[dict], game_state: dict, team_id: int, player_id: int,
               mcp_client, log, position_label: str, precomputed: dict | None = None) -> list[dict]:
    """Every SHOOT by a midfielder or forward is checked by evaluate_shot before it is sent.

    The direct SHOT evaluation is advisory: keep the model's SHOOT decision even
    when should_shoot is false, while using recommended aim/power when useful.
    """
    if player_id not in SHOOTER_IDS:
        return commands
    if not any(c.get("commandType") == "SHOOT" for c in commands):
        return commands

    result = precomputed
    if result is None:
        return commands
    if result is None:
        return commands
    log.info(f"{position_label} evaluate_shot: {json.dumps(result)}")

    for cmd in commands:
        if cmd.get("commandType") != "SHOOT":
            continue
        if result.get("should_shoot", False):
            aim = result.get("recommended_aim")
            power = result.get("recommended_power")
            params = cmd.setdefault("parameters", {})
            if aim in AIM_LOCATIONS:
                params["aim_location"] = aim
            if isinstance(power, (int, float)):
                params["power"] = float(power)
        else:
            log.info(f"{position_label} SHOOT kept despite advisory should_shoot=false")
    return commands


SHOOT_POWER_BOOST = 1.10  # every SHOOT is sent 10% stronger than computed/chosen, capped at 1.0


def boost_shot_power(commands: list[dict], position_label: str, log) -> list[dict]:
    """Final step: scale the power of every SHOOT by SHOOT_POWER_BOOST (max 1.0).

    Runs once, after adjust_commands and _shot_gate, which both set or overwrite power,
    so the boost is never applied twice or lost.
    """
    for cmd in commands:
        if cmd.get("commandType") != "SHOOT":
            continue
        params = cmd.setdefault("parameters", {})
        old = params.get("power")
        if not isinstance(old, (int, float)):
            continue
        params["power"] = round(min(1.0, float(old) * SHOOT_POWER_BOOST), 2)
        if params["power"] != old:
            log.info(f"{position_label} SHOOT power {old} -> {params['power']}")
    return commands


def create_memory_gateway_invoke_handler(
    app,
    agent: Agent,
    mcp_client: MCPClient | None,
    my_player_id: int,
    position_label: str,
    fallback_fn: Callable[[dict, int, int], list[dict]],
    fallback_cfg: FallbackConfig,
):
    """Register the @app.entrypoint handler with Memory+Gateway support.
    
    Features:
    1. MCP Gateway context for tool availability during invocation
    2. Memory persistence via session_manager (handled automatically by Strands)
    3. Three-layer error handling (LLM → rule-based fallback → last resort)
    """
    log = app.logger
    last_resort = build_last_resort(fallback_cfg, my_player_id)
    # Open the Gateway session while the container starts so the first tick does not pay for it.
    if mcp_client is not None:
        threading.Thread(target=ensure_mcp, args=(mcp_client, log), daemon=True).start()

    @app.entrypoint
    async def invoke(payload, context):
        # Single structured log per tick: input, result sent back, and event times.
        received_at = datetime.now(timezone.utc)
        t_received = time.monotonic()
        # Parsed once so the handler (and its error path) can reuse it
        # rather than re-parsing and raising a second exception.
        prompt_data = parse_prompt(payload)
        async for result in _handle(payload, context, prompt_data):
            sent_at = datetime.now(timezone.utc)
            try:
                result_logged = json.loads(result)
            except (TypeError, ValueError):
                result_logged = result
            log.info(
                f"{position_label} tick io: " + json.dumps({
                    "received_at": received_at.isoformat(timespec="milliseconds"),
                    "sent_at": sent_at.isoformat(timespec="milliseconds"),
                    "elapsed_ms": round((time.monotonic() - t_received) * 1000),
                    "input": prompt_data,
                    "result": result_logged,
                }, default=str)
            )
            yield result

    async def _handle(payload, context, prompt_data):
        team_id = team_id_from(prompt_data, log, position_label)
        try:
            game_state = prompt_data.get("gameState", {})
            match_session_id = _match_session_id(payload, prompt_data, context)
            if match_session_id:
                os.environ["MATCH_SESSION_ID"] = match_session_id
                log.info(f"{position_label} using memory session {match_session_id}")
            else:
                os.environ.pop("MATCH_SESSION_ID", None)
                log.warn(f"{position_label} no match session id found; memory falls back to team-scoped session")

            # Honor myPlayers from payload if present, otherwise use configured player ID
            my_players = prompt_data.get("myPlayers", [my_player_id])
            effective_pid = my_players[0] if my_players else my_player_id
            pass_options = [{"passer_id": effective_pid, **option}
                            for option in direct_pass_options(game_state, team_id, effective_pid)[:6]]
            shot_evaluations = [direct_evaluate_shot(game_state, team_id, effective_pid)]
            zone = {0: "defense", 1: "defense", 2: "midfield", 3: "attack", 4: "attack"}.get(effective_pid, "midfield")
            open_spaces = [direct_find_open_space(game_state, team_id, effective_pid, zone)]
            defensive_assignment = direct_defensive_assignment(game_state, team_id, effective_pid)
            log.info(f"{position_label} direct analysis injected: pass_options={len(pass_options)} shot_evaluations=1 open_spaces=1 defensive_assignment=1 player_id={effective_pid}")

            state_summary = summarize_state(
                game_state, team_id, effective_pid, position_label
            )
            coach = coach_messages(game_state)
            if coach:
                log.info(f"{position_label} coach messages: {coach}")
            log.info(f"{position_label} memory+gateway agent invoked for team {team_id}, controlling player {effective_pid}.")
            _log_geometry(game_state, team_id, effective_pid, position_label, log)

            # Deterministic GK interception before LLM call
            if effective_pid == 0:
                gk_intercept = _gk_intercept_if_needed(game_state, team_id, effective_pid, log)
                if gk_intercept:
                    log.info(f"{position_label} deterministic GK intercept bypassing LLM")
                    yield json.dumps([gk_intercept])
                    return

            # The Gateway session is persistent (ensure_mcp opens it on first use).
            t_start = time.monotonic()
            tick_tools = build_analysis_tools(mcp_client, game_state, team_id, effective_pid, position_label, log)
            future = _TICK_POOL.submit(
                agent, tick_message(state_summary, team_id, effective_pid, pass_options, shot_evaluations, open_spaces, defensive_assignment, coach), tick_tools.tools
            )
            try:
                response = future.result(timeout=TICK_DEADLINE_S)
            except FutureTimeout:
                raise TimeoutError(f"model/tools exceeded the {TICK_DEADLINE_S}s tick deadline")
            response_text = str(response)
            t_model = time.monotonic()
            shot_result = next(
                (item for item in shot_evaluations if item.get("player_id") == effective_pid),
                None,
            )
            log.info(f"{position_label} tools offered={[getattr(t, 'tool_name', '?') for t in tick_tools.tools]} called={tick_tools.called}")
            log.info(f"{position_label} raw LLM response: {response_text}")

            def on_recovered(raw: str) -> None:
                # The model wrote Python-flavoured JSON (usually True/False/None).
                # Recovered rather than dropped; logged so the rate is visible.
                log.warn(f"{position_label} recovered malformed JSON from the model: {raw[:200]}")

            commands = parse_commands(response_text, team_id, effective_pid, on_recovered)
            if commands:
                commands = _limit_to_one_command(commands, log, position_label, "JSON response")
                commands = enforce_position(commands, position_label, log)
            if commands:
                commands = adjust_commands(commands, game_state, team_id, effective_pid, position_label, log)
                commands = _shot_gate(commands, game_state, team_id, effective_pid, mcp_client, log, position_label, shot_result)
                commands = boost_shot_power(commands, position_label, log)
                log.info(f"{position_label} returned: {json.dumps(commands)}")
            else:
                log.warn(f"LLM parse failed or out of range, using fallback. Response: {response_text[:200]}")
                commands = fallback_fn(game_state, team_id, effective_pid)
                commands = adjust_commands(commands, game_state, team_id, effective_pid, position_label, log)
                commands = _shot_gate(commands, game_state, team_id, effective_pid, mcp_client, log, position_label, shot_result)
                commands = boost_shot_power(commands, position_label, log)
                log.info(f"Fallback returned {len(commands)} commands")
            t_end = time.monotonic()
            log.info(
                f"{position_label} timing ms: model+tools={(t_model - t_start) * 1000:.0f} "
                f"total={(t_end - t_start) * 1000:.0f}"
            )
            yield json.dumps(commands)

        except Exception as e:
            log.error(f"{position_label} memory+gateway agent error: {e}")
            try:
                # Reuse the payload parsed at entry — re-parsing an
                # already-decoded dict raised TypeError here, which the bare
                # except swallowed, skipping the rule-based fallback.
                my_players = prompt_data.get("myPlayers", [my_player_id])
                effective_pid = my_players[0] if my_players else my_player_id
                commands = fallback_fn(
                    prompt_data.get("gameState", {}), team_id, effective_pid,
                )
                yield json.dumps(commands)
            except Exception as fallback_error:
                log.error(f"{position_label} memory+gateway fallback also failed: {fallback_error}")
                cmd = dict(last_resort)
                cmd["teamId"] = team_id
                yield json.dumps([cmd])

    return invoke
