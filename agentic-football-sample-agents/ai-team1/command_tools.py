"""Local Strands tools that emit valid football match commands.

The model picks its final action by calling exactly one of these tools instead
of hand-writing command JSON. This removes a whole class of failures seen in
match logs (``x``/``y`` instead of ``target_x``/``target_y``, ``target_player``
instead of ``target_player_id``, tactical tool names like ``EVALUATE_SHOT``
emitted as commands).

Each enabled position-specific tool:
  1. returns a one-element command array (teamId/playerId are added later by
     ``parse_commands`` in the invoke handler), and
  2. asks the agent loop to stop after the current tool batch, so the model is
     not called a second time just to restate the command. That saves one full
     Bedrock round-trip per tick.

Parameter names/enums follow the command spec used by every team prompt:
  MOVE_TO: target_x, target_y, sprint
  PASS: target_player_id, type (GROUND|AERIAL|THROUGH)
  SHOOT: aim_location (TL|TR|BL|BR|CENTER), power (0-1)
  SLIDE_TACKLE: target_player_id, sprint, distance (0-2; only when within 2 units)
  GK_DISTRIBUTE: target_player_id, method (THROW|KICK)
  PRESS_BALL: intensity (0-1)
  MARK: target_player_id, tightness (LOOSE|TIGHT)
  INTERCEPT: aggressive
  FOLLOW_PLAYER: target_player_id, target_team (HOME|AWAY), distance
  SET_STANCE: stance (0=Balanced, 1=Attack, 2=Defend)
  CLEAR_OVERRIDE: {}
  RESET: {}  (clears overrides for the WHOLE team)

deploy_all.py stages this file into each agent directory next to
memory_gateway_agent_base.py.
"""

import json
import logging
import os

from strands import tool
from strands.types.tools import ToolContext

logger = logging.getLogger(__name__)

AIM_LOCATIONS = ("TL", "TR", "BL", "BR", "CENTER")
PASS_TYPES = ("GROUND", "AERIAL", "THROUGH")
GK_METHODS = ("THROW", "KICK")
TIGHTNESS = ("TIGHT", "LOOSE")
TEAMS = ("HOME", "AWAY")


def _bound(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _move_bounds() -> tuple[float, float, float, float]:
    return (
        _bound("MATCH_FIELD_MIN_X", -55.0),
        _bound("MATCH_FIELD_MAX_X", 55.0),
        _bound("MATCH_FIELD_MIN_Y", -35.0),
        _bound("MATCH_FIELD_MAX_Y", 35.0),
    )


def _finish(tool_context: ToolContext, command_type: str, parameters: dict, duration: int) -> list[dict]:
    """Build the command and stop the agent loop after this tool batch.

    The command JSON is also passed as the cancel message so Strands appends it
    as the final assistant message. That keeps the persisted memory history
    alternating user/assistant (Bedrock rejects two user turns in a row) and
    makes ``str(response)`` the command itself.
    """
    commands = [{"commandType": command_type, "parameters": parameters, "duration": max(0, int(duration))}]
    try:
        tool_context.agent.cancel(message=json.dumps(commands), after_current_tools=True)
    except (AttributeError, TypeError) as e:
        # Older Strands without deferred cancel: the model just gets one more
        # turn; the handler still extracts the command from the tool result.
        logger.debug(f"deferred cancel unavailable: {e}")
    return commands


def _pick(value, allowed: tuple, default: str) -> str:
    value = str(value or "").upper()
    if value == "LOFTED":  # common model synonym
        value = "AERIAL"
    return value if value in allowed else default


def _unit(value, default: float) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


@tool(name="cmd_move_to", context=True)
def cmd_move_to(tool_context: ToolContext, target_x: float, target_y: float, sprint: bool = False) -> list[dict]:
    """FINAL ACTION: run to a point on the field.

    Args:
        target_x: Field x in [-55, 55].
        target_y: Field y in [-35, 35].
        sprint: Sprint (costs stamina).
    """
    min_x, max_x, min_y, max_y = _move_bounds()
    params = {
        "target_x": max(min_x, min(max_x, float(target_x))),
        "target_y": max(min_y, min(max_y, float(target_y))),
        "sprint": bool(sprint),
    }
    return _finish(tool_context, "MOVE_TO", params, 0)


@tool(name="cmd_pass", context=True)
def cmd_pass(tool_context: ToolContext, target_player_id: int, type: str = "GROUND") -> list[dict]:
    """FINAL ACTION: pass the ball to a teammate (only if you have the ball).

    Args:
        target_player_id: Teammate id (0=GK, 1=DEF, 2=MID, 3=FWD1, 4=FWD2).
        type: GROUND, AERIAL or THROUGH.
    """
    params = {"target_player_id": int(target_player_id), "type": _pick(type, PASS_TYPES, "GROUND")}
    return _finish(tool_context, "PASS", params, 0)


@tool(name="cmd_shoot", context=True)
def cmd_shoot(tool_context: ToolContext, aim_location: str = "CENTER", power: float = 0.9) -> list[dict]:
    """FINAL ACTION: shoot at goal (only if you have the ball).

    Args:
        aim_location: TL, TR, BL, BR or CENTER.
        power: Shot power in [0, 1].
    """
    params = {"aim_location": _pick(aim_location, AIM_LOCATIONS, "CENTER"), "power": _unit(power, 0.9)}
    return _finish(tool_context, "SHOOT", params, 0)


@tool(name="cmd_press_ball", context=True)
def cmd_press_ball(tool_context: ToolContext, intensity: float = 0.8, duration: int = 3) -> list[dict]:
    """FINAL ACTION: press the opponent ball carrier.

    Args:
        intensity: Pressing intensity in [0, 1].
        duration: Ticks to maintain the press.
    """
    return _finish(tool_context, "PRESS_BALL", {"intensity": _unit(intensity, 0.8)}, duration)


@tool(name="cmd_mark", context=True)
def cmd_mark(tool_context: ToolContext, target_player_id: int, tightness: str = "TIGHT", duration: int = 3) -> list[dict]:
    """FINAL ACTION: man-mark an opponent.

    Args:
        target_player_id: Opponent player id to mark.
        tightness: TIGHT or LOOSE.
        duration: Ticks to maintain the marking.
    """
    params = {"target_player_id": int(target_player_id), "tightness": _pick(tightness, TIGHTNESS, "TIGHT")}
    return _finish(tool_context, "MARK", params, duration)


@tool(name="cmd_intercept", context=True)
def cmd_intercept(tool_context: ToolContext, aggressive: bool = False, duration: int = 2) -> list[dict]:
    """FINAL ACTION: predict and intercept the ball / passing lane.

    Args:
        aggressive: Commit harder to the interception.
        duration: Ticks to maintain the intercept behaviour.
    """
    return _finish(tool_context, "INTERCEPT", {"aggressive": bool(aggressive)}, duration)


@tool(name="cmd_follow_player", context=True)
def cmd_follow_player(
    tool_context: ToolContext,
    target_player_id: int,
    target_team: str,
    distance: float = 3.0,
    duration: int = 3,
) -> list[dict]:
    """FINAL ACTION: follow a player at a fixed distance.

    Args:
        target_player_id: Player id to follow.
        target_team: HOME or AWAY (team of the player being followed).
        distance: Follow distance in metres.
        duration: Ticks to maintain following.
    """
    params = {
        "target_player_id": int(target_player_id),
        "target_team": _pick(target_team, TEAMS, "AWAY"),
        "distance": float(distance),
    }
    return _finish(tool_context, "FOLLOW_PLAYER", params, duration)


@tool(name="cmd_slide_tackle", context=True)
def cmd_slide_tackle(
    tool_context: ToolContext, target_player_id: int = -1, sprint: bool = True, distance: float = 2.0
) -> list[dict]:
    """FINAL ACTION: risky slide tackle only when the ball carrier is within 2 units.

    Args:
        target_player_id: Opponent id, or -1 for the current ball carrier.
        sprint: Sprint into the tackle.
        distance: Tackle reach distance, clamped to [0, 2].
    """
    try:
        tackle_distance = max(0.0, min(2.0, float(distance)))
    except (TypeError, ValueError):
        tackle_distance = 2.0
    params = {"target_player_id": int(target_player_id), "sprint": bool(sprint), "distance": tackle_distance}
    return _finish(tool_context, "SLIDE_TACKLE", params, 0)


@tool(name="cmd_gk_distribute", context=True)
def cmd_gk_distribute(tool_context: ToolContext, target_player_id: int, method: str = "THROW") -> list[dict]:
    """FINAL ACTION (goalkeeper holding the ball only): distribute to a teammate.

    Args:
        target_player_id: Teammate id (1=DEF, 2=MID, 3=FWD1, 4=FWD2).
        method: THROW or KICK.
    """
    params = {"target_player_id": int(target_player_id), "method": _pick(method, GK_METHODS, "THROW")}
    return _finish(tool_context, "GK_DISTRIBUTE", params, 0)


@tool(name="cmd_set_stance", context=True)
def cmd_set_stance(tool_context: ToolContext, stance: int) -> list[dict]:
    """FINAL ACTION: set tactical stance.

    Args:
        stance: 0=Balanced, 1=Attack, 2=Defend.
    """
    stance = int(stance)
    return _finish(tool_context, "SET_STANCE", {"stance": stance if stance in (0, 1, 2) else 0}, 0)


@tool(name="cmd_clear_override", context=True)
def cmd_clear_override(tool_context: ToolContext) -> list[dict]:
    """FINAL ACTION: clear your own override and return to default AI behaviour."""
    return _finish(tool_context, "CLEAR_OVERRIDE", {}, 0)


@tool(name="cmd_reset", context=True)
def cmd_reset(tool_context: ToolContext) -> list[dict]:
    """FINAL ACTION: clear overrides for the WHOLE TEAM. Almost never correct - prefer cmd_move_to or cmd_clear_override."""
    return _finish(tool_context, "RESET", {}, 0)


COMMAND_TOOLS = [
    cmd_move_to,
    cmd_pass,
    cmd_shoot,
    cmd_press_ball,
    cmd_mark,
    cmd_intercept,
    cmd_follow_player,
    cmd_slide_tackle,
    cmd_gk_distribute,
    cmd_set_stance,
    cmd_clear_override,
    cmd_reset,
]

COMMAND_TOOL_NAMES = {t.tool_name for t in COMMAND_TOOLS}

# Keep the model's action surface small and role-specific.  The full list is
# retained for compatibility and as a safe fallback for unknown positions.
POSITION_COMMAND_TOOLS = {
    "GK": [cmd_move_to, cmd_gk_distribute, cmd_intercept, cmd_press_ball, cmd_set_stance],
    "DEF": [cmd_move_to, cmd_pass, cmd_mark, cmd_follow_player, cmd_intercept, cmd_press_ball, cmd_slide_tackle, cmd_set_stance],
    "MID": [cmd_move_to, cmd_pass, cmd_shoot, cmd_intercept, cmd_press_ball, cmd_set_stance],
    "FWD1": [cmd_move_to, cmd_pass, cmd_shoot, cmd_press_ball, cmd_set_stance],
    "FWD2": [cmd_move_to, cmd_pass, cmd_shoot, cmd_press_ball, cmd_set_stance],
}


def command_tools_for_position(position_label: str):
    """Return only the final-action tools relevant to a position."""
    return POSITION_COMMAND_TOOLS.get(position_label.upper(), COMMAND_TOOLS)
