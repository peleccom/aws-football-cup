"""Invoke handler for Memory+Gateway-enabled agents.

Combines capabilities from:
- gateway_invoke_handler.py: MCP Gateway context for tools
- agent_base.py: Standard error handling and fallback logic
- Memory: Automatic session management via session_manager

The session_manager handles memory persistence automatically.
"""

import json
import os
from typing import Callable
from strands import Agent
from strands.tools.mcp.mcp_client import MCPClient

from agent_base import parse_prompt, team_id_from
from field_geometry import get_pitch_bounds
from parsing import parse_commands
from state import summarize_state
from fallback import FallbackConfig, build_last_resort

COMMAND_TOOL_PREFIX = "cmd_"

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


def extract_tool_commands(messages: list, team_id: int, player_id: int) -> list[dict]:
    """Return the command produced by the latest successful ``cmd_*`` tool call this turn.

    Walks backwards through the conversation and stops at the user prompt that
    started the current turn (a user message with a text block), so commands
    from previous ticks restored by the memory session are never reused.
    """
    current_turn = []
    for message in reversed(messages):
        content = message.get("content", []) or []
        if message.get("role") == "user" and any("text" in block for block in content):
            break
        current_turn.append(message)

    cmd_tool_ids = set()
    for message in current_turn:
        for block in message.get("content", []) or []:
            tool_use = block.get("toolUse")
            if tool_use and str(tool_use.get("name", "")).startswith(COMMAND_TOOL_PREFIX):
                cmd_tool_ids.add(tool_use.get("toolUseId"))

    # current_turn is newest-first, so the first match is the latest command.
    for message in current_turn:
        for block in reversed(message.get("content", []) or []):
            result = block.get("toolResult")
            if not result or result.get("toolUseId") not in cmd_tool_ids:
                continue
            if result.get("status") != "success":
                continue
            for item in result.get("content", []) or []:
                text = item.get("text")
                if text:
                    commands = parse_commands(text, team_id, player_id)
                    if commands:
                        return commands[:1]
    return []


def _limit_to_one_command(commands: list[dict], log, position_label: str, source: str) -> list[dict]:
    if len(commands) > 1:
        log.warn(f"{position_label} produced {len(commands)} commands from {source}; keeping only the first command")
    return commands[:1]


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

            if mcp_client is None:
                response = agent(state_summary)
            else:
                with mcp_client:
                    response = agent(state_summary)
            response_text = str(response)
            log.info(f"{position_label} raw LLM response: {response_text}")

            tool_commands = extract_tool_commands(agent.messages, team_id, effective_pid)
            if tool_commands:
                tool_commands = _limit_to_one_command(tool_commands, log, position_label, "command tool")
                log.info(f"{position_label} command tool returned: {json.dumps(tool_commands)}")
                yield json.dumps(tool_commands)
                return

            def on_recovered(raw: str) -> None:
                # The model wrote Python-flavoured JSON (usually `True`/`False`/`None`).
                # We recovered it rather than dropping the command and falling back —
                # logged so you can see how often your model does this.
                log.warn(f"{position_label} recovered malformed JSON from the model: {raw[:200]}")

            commands = parse_commands(response_text, team_id, effective_pid, on_recovered)

            if commands:
                commands = _limit_to_one_command(commands, log, position_label, "raw response")
                log.info(f"LLM+memory+tools returned {len(commands)} commands: "
                         f"{[c.get('commandType') for c in commands]}")
                yield json.dumps(commands)
            else:
                log.warn(f"LLM parse failed, using fallback. Response: {response_text[:200]}")
                commands = fallback_fn(game_state, team_id, effective_pid)
                log.info(f"Fallback returned {len(commands)} commands")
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
