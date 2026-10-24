"""Invoke handler for Gateway-enabled agents.

Two modes of MCP tool integration are supported:

1. **Legacy raw-schema mode** (gateway team): tools are eagerly listed via
   `list_tools_sync()` at agent creation, and the invoke handler wraps the
   call in `with mcp_client:` so the connection is active for tool execution.
   This is the original gateway-team approach.

2. **ToolProvider mode** (team1): `MCPClient` is passed to the Agent as a
   ToolProvider (`tools=[mcp_client]`). Strands then manages the client
   lifecycle internally — calling `load_tools()` lazily and executing tool
   calls through the same client. In this mode the invoke handler must NOT
   wrap the call in `with mcp_client:` — that causes "client session is
   currently running" errors.

The handler auto-detects which mode is active by checking whether the agent's
tools list contains the MCPClient instance itself (ToolProvider mode) or raw
tool dicts (legacy mode).
"""

import json
from typing import Callable
from strands import Agent
from strands.tools.mcp.mcp_client import MCPClient

from agent_base import parse_prompt, team_id_from
from parsing import parse_commands
from state import summarize_state
from fallback import FallbackConfig, build_last_resort


def _is_tool_provider_mode(agent: Agent, mcp_client: MCPClient) -> bool:
    """True when the agent was created with tools=[mcp_client] (ToolProvider mode)."""
    # Strands stores tools internally; we check if any tool is our MCPClient
    # or if the agent's tool registry knows about our client.
    # A reliable proxy: in ToolProvider mode the agent has no raw schemas
    # pre-loaded, so `agent.tools` is empty or contains the client.
    try:
        agent_tools = getattr(agent, "_tools", None) or getattr(agent, "tools", None) or []
        if not agent_tools:
            return True  # No tools loaded yet — ToolProvider will load them lazily
        return any(t is mcp_client for t in agent_tools)
    except Exception:
        return False


def create_gateway_invoke_handler(
    app,
    agent: Agent,
    mcp_client: MCPClient,
    my_player_id: int,
    position_label: str,
    fallback_fn: Callable[[dict, int, int], list[dict]],
    fallback_cfg: FallbackConfig,
):
    """Register the @app.entrypoint handler with Gateway MCP context."""
    log = app.logger
    last_resort = build_last_resort(fallback_cfg, my_player_id)
    tool_provider_mode = _is_tool_provider_mode(agent, mcp_client)
    log.info(f"{position_label} invoke handler mode: "
             f"{'ToolProvider' if tool_provider_mode else 'legacy raw-schema'}")

    @app.entrypoint
    async def invoke(payload, context):
        # Parsed once, outside the try, so the error handler can reuse it
        # rather than re-parsing and raising a second exception.
        prompt_data = parse_prompt(payload)
        team_id = team_id_from(prompt_data, log, position_label)
        try:
            game_state = prompt_data.get("gameState", {})

            # Honor myPlayers from payload if present, otherwise use configured player ID
            my_players = prompt_data.get("myPlayers", [my_player_id])
            effective_pid = my_players[0] if my_players else my_player_id

            state_summary = summarize_state(
                game_state, team_id, effective_pid, position_label
            )
            log.info(f"{position_label} gateway agent invoked for team {team_id}, controlling player {effective_pid}")

            if tool_provider_mode:
                # Strands manages the MCPClient lifecycle for tool execution.
                # Do NOT wrap in `with mcp_client:` — that causes nested-session errors.
                response = agent(state_summary)
            else:
                # Legacy mode: raw schemas were pre-loaded; we must enter the
                # client context so tool calls have an active connection.
                with mcp_client:
                    response = agent(state_summary)
            response_text = str(response)

            commands = parse_commands(response_text, team_id, effective_pid)

            # Filter out MCP tool names that leaked into the response as text.
            # The LLM sometimes emits `{"commandType":"calculate_pass_options",...}`
            # instead of using the proper ToolUse API — those are not valid game
            # commands and must be replaced with fallback behavior.
            valid_commands = [
                c for c in commands
                if c.get("commandType") not in {
                    "calculate_pass_options", "evaluate_shot",
                    "find_open_space", "get_defensive_assignment",
                }
            ]

            if valid_commands:
                log.info(f"LLM+tools returned {len(valid_commands)} commands: "
                         f"{[c.get('commandType') for c in valid_commands]}")
                yield json.dumps(valid_commands)
            else:
                if commands:  # We parsed something, but it was all tool names
                    log.warn(f"LLM returned tool names as commands, using fallback. "
                             f"Response: {response_text[:200]}")
                else:
                    log.warn(f"LLM parse failed, using fallback. Response: {response_text[:200]}")
                commands = fallback_fn(game_state, team_id, effective_pid)
                yield json.dumps(commands)

        except Exception as e:
            log.error(f"{position_label} gateway agent error: {e}")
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
                log.error(f"{position_label} gateway fallback also failed: {fallback_error}")
                cmd = dict(last_resort)
                cmd["teamId"] = team_id
                yield json.dumps([cmd])

    return invoke
