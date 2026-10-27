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
from datetime import timedelta
from typing import Callable
from strands import Agent, tool
from strands.tools.mcp.mcp_client import MCPClient

from agent_base import parse_prompt, team_id_from
from field_geometry import get_goal_positions, get_pitch_bounds
from parsing import parse_commands
from shared_prompt import POSITION_COMMANDS, POSITION_ANALYSIS, ANALYSIS_SPEC
from state import summarize_state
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


# Lateral distance (field units) inside which the goalkeeper counts as central.
GK_CENTRAL_Y = 1.0
GK_MAX_DEPTH = 15.0  # how far the goalkeeper may move off its own goal line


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
SHOOTER_IDS = (2, 3, 4)  # players whose SHOOT goes through the evaluate_shot gate (MID + forwards)
# Forwards must stay at least this far into the opponent half (field units from
# the centre line). Direction comes from the side: HOME (team 0) attacks +x,
# AWAY (team 1) attacks -x.
FWD_MIN_ATTACK_X = 15.0


def attack_sign(game_state: dict, team_id: int) -> float:
    """+1.0 if this side attacks toward +x, -1.0 if toward -x."""
    _, opp_goal_x = get_goal_positions(game_state, team_id)
    return 1.0 if opp_goal_x > 0 else -1.0


PRESSURE_RADIUS = 5.0  # field units; an opponent this close counts as pressing


def _holds_ball(game_state: dict, team_id: int, player_id: int) -> bool:
    holder_id = (game_state.get("ball", {}) or {}).get("possessionAgentId")
    if not holder_id:
        return False
    for p in game_state.get("players", []) or []:
        if p.get("agentId") == holder_id and _is_home(p) == (team_id == 0) and _player_idx_of(p) == player_id:
            return True
    return False


def _under_pressure(game_state: dict, team_id: int, player_id: int) -> bool:
    me = next((p for p in game_state.get("players", []) or []
               if _player_idx_of(p) == player_id and _is_home(p) == (team_id == 0)), None)
    if not me:
        return False
    mp = me.get("position") or {}
    for p in game_state.get("players", []) or []:
        if _is_home(p) == (team_id == 0):
            continue
        op = p.get("position") or {}
        if math.hypot(float(op.get("x", 0)) - float(mp.get("x", 0)), float(op.get("y", 0)) - float(mp.get("y", 0))) <= PRESSURE_RADIUS:
            return True
    return False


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


def _pressed_forward_must_pass(cmd: dict, game_state: dict, team_id: int, player_id: int, position_label: str, log) -> None:
    """A forward holding the ball under pressure passes instead of moving or shooting."""
    if player_id not in FORWARD_IDS or cmd.get("commandType") == "PASS":
        return
    if not _holds_ball(game_state, team_id, player_id) or not _under_pressure(game_state, team_id, player_id):
        return
    target = _best_pass_target(game_state, team_id, player_id)
    if target is None:
        return
    log.info(f"{position_label} holds ball under pressure, {cmd.get('commandType')} -> PASS to {target}")
    cmd["commandType"] = "PASS"
    cmd["parameters"] = {"target_player_id": target, "type": "GROUND"}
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
    - GK MOVE_TO: keep the goalkeeper within GK_MAX_DEPTH of its own goal line.
    - GK with the ball: always GK_DISTRIBUTE to DEF (player 1); no run-with-ball.
    - Outfield player near a loose or opponent-held ball that repeats MOVE_TO
      IDLE_MOVE_LIMIT times in a row: PRESS_BALL instead.
    """
    players = game_state.get("players", []) or []
    holder_side = _ball_holder_side(game_state, team_id)
    for cmd in commands:
        ctype = cmd.get("commandType")
        params = cmd.setdefault("parameters", {})
        _forward_into_attack(cmd, game_state, team_id, player_id, position_label, log)
        _pressed_forward_must_pass(cmd, game_state, team_id, player_id, position_label, log)
        ctype = cmd.get("commandType")
        params = cmd.setdefault("parameters", {})
        if player_id == 0 and holder_side == "us" and ctype != "GK_DISTRIBUTE":
            log.info(f"{position_label} holds ball, {ctype} -> GK_DISTRIBUTE to DEF")
            cmd["commandType"] = "GK_DISTRIBUTE"
            cmd["parameters"] = {"target_player_id": 1, "method": "THROW"}
            cmd["duration"] = 0
            ctype = "GK_DISTRIBUTE"
            params = cmd["parameters"]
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
        if ctype == "MOVE_TO" and player_id == 0 and "target_x" in params:
            my_goal_x, _ = get_goal_positions(game_state, team_id)
            x = float(params["target_x"])
            # Own goal at x=-55 (team 0) or x=+55 (team 1): keep the keeper
            # within GK_MAX_DEPTH of that line.
            if my_goal_x < 0:
                limited = min(x, my_goal_x + GK_MAX_DEPTH)
            else:
                limited = max(x, my_goal_x - GK_MAX_DEPTH)
            if limited != x:
                params["target_x"] = limited
                log.info(f"{position_label} GK MOVE_TO x {x} clamped to {limited}")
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


def tick_message(state_summary: str, team_id: int, player_id: int) -> str:
    # The handler injects team_id/player_id into every tool call; the model needs neither.
    return state_summary


def _shot_gate(commands: list[dict], game_state: dict, team_id: int, player_id: int,
               mcp_client, log, position_label: str, precomputed: dict | None = None) -> list[dict]:
    """Every SHOOT by a midfielder or forward is checked by evaluate_shot before it is sent.

    should_shoot true  -> keep SHOOT, use the tool's aim and power.
    should_shoot false -> PASS to the most advanced teammate, else move forward.
    No usable result   -> the shot is allowed unchanged and the gap is logged.
    """
    if player_id not in SHOOTER_IDS:
        return commands
    if not any(c.get("commandType") == "SHOOT" for c in commands):
        return commands

    result = precomputed
    if result is None:
        result = call_evaluate_shot(mcp_client, game_state, team_id, player_id, log, position_label)
    if result is None:
        log.warn(f"{position_label} evaluate_shot unavailable; shot sent unchecked")
        return commands
    log.info(f"{position_label} evaluate_shot: {json.dumps(result)}")

    for cmd in commands:
        if cmd.get("commandType") != "SHOOT":
            continue
        if not result.get("should_shoot", False):
            target = _best_pass_target(game_state, team_id, player_id)
            if target is not None:
                cmd["commandType"] = "PASS"
                cmd["parameters"] = {"target_player_id": target, "type": "GROUND"}
            else:
                mx = attack_sign(game_state, team_id) * 25.0
                my = float(((_player_by_index(game_state.get("players", []) or [], team_id, player_id,
                                              want_same_team=True) or {}).get("position") or {}).get("y", 0.0))
                cmd["commandType"] = "MOVE_TO"
                cmd["parameters"] = {"target_x": mx, "target_y": my, "sprint": False}
            cmd["duration"] = 0
            log.info(f"{position_label} shot rejected (probability {result.get('success_probability')}), sent {cmd['commandType']}")
        else:
            aim = result.get("recommended_aim")
            power = result.get("recommended_power")
            params = cmd.setdefault("parameters", {})
            if aim in AIM_LOCATIONS:
                params["aim_location"] = aim
            if isinstance(power, (int, float)):
                params["power"] = float(power)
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
        # Parsed once, outside the try, so the error handler can reuse it
        # rather than re-parsing and raising a second exception.
        prompt_data = parse_prompt(payload)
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

            state_summary = summarize_state(
                game_state, team_id, effective_pid, position_label
            )
            log.info(f"{position_label} memory+gateway agent invoked for team {team_id}, controlling player {effective_pid}.")

            # The Gateway session is persistent (ensure_mcp opens it on first use).
            t_start = time.monotonic()
            tick_tools = build_analysis_tools(mcp_client, game_state, team_id, effective_pid, position_label, log)
            future = _TICK_POOL.submit(agent, tick_message(state_summary, team_id, effective_pid), tick_tools.tools)
            try:
                response = future.result(timeout=TICK_DEADLINE_S)
            except FutureTimeout:
                raise TimeoutError(f"model/tools exceeded the {TICK_DEADLINE_S}s tick deadline")
            response_text = str(response)
            t_model = time.monotonic()
            shot_result = tick_tools.results.get("evaluate_shot")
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
                log.info(f"{position_label} returned: {json.dumps(commands)}")
            else:
                log.warn(f"LLM parse failed or out of range, using fallback. Response: {response_text[:200]}")
                commands = fallback_fn(game_state, team_id, effective_pid)
                commands = adjust_commands(commands, game_state, team_id, effective_pid, position_label, log)
                commands = _shot_gate(commands, game_state, team_id, effective_pid, mcp_client, log, position_label, shot_result)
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
