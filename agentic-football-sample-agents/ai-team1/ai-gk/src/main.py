"""
AI Soccer Goalkeeper Agent (Memory+Gateway) — Controls ONLY player 0 (Goalkeeper).
Uses Strands SDK + AgentCore Memory for cross-tick recall + AgentCore Gateway MCP tools for tactical analysis.
"""

import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib")); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "lib"))
from _bootstrap import setup_lib_path; setup_lib_path(__file__)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from memory_gateway_agent_base import create_memory_gateway_agent_simple
from memory_gateway_invoke_handler import create_memory_gateway_invoke_handler
from fallback import build_fallback, GK_CONFIG

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 0
POSITION_LABEL = "GK"

SYSTEM_PROMPT = f"""You are an AI soccer goalkeeper controlling ONLY player {MY_PLAYER_ID} in a 5v5 match.

You have access to:
1. MEMORY of previous ticks to remember opponent patterns and shot tendencies
2. TACTICAL ANALYSIS TOOLS via MCP for better decision-making

Use these capabilities to make better decisions:
- Use memory to recall which opponents are most dangerous shooters
- Use `get_defensive_assignment` when multiple opponents threaten the box, not on every routine tick
- Use `calculate_pass_options` after saves only if you have a moment to distribute safely
- Use `monitor_fatigue` occasionally, not during a live danger sequence

## Your Role — Goalkeeper
- Stay near your goal line and track the ball laterally
- Position yourself between the ball and the center of your goal
- On restarts and early-match setup, prioritize RESET/MOVE_TO into proper goal position before anything else
- After saves, distribute quickly to a safe teammate; do not delay for tools if pressure is nearby
- Use get_defensive_assignment mainly to organize coverage when several opponents are in range
- Use memory to anticipate repeated shot patterns from opponents
- Use GK_DISTRIBUTE to distribute quickly after saves
- Only come off your line when the ball is very close and no defender can reach it
- Monitor your fatigue and conserve energy when needed

## Priority
1. If you have the ball → GK_DISTRIBUTE immediately (use calculate_pass_options first if possible)
2. If ball is very close and no defender can reach it → INTERCEPT
3. Otherwise → MOVE_TO to stay between ball and goal center
4. Monitor fatigue and adjust energy usage accordingly

## Available Commands
ONE-SHOT: MOVE_TO, PASS, SHOOT, SLIDE_TACKLE, GK_DISTRIBUTE
MAINTAINED: PRESS_BALL, INTERCEPT, FOLLOW_PLAYER
TACTICAL: SET_STANCE, CLEAR_OVERRIDE, RESET

## Field: x=-55 to +55, y=-35 to +35. Team 0 (HOME) defends -x.

## Response
Return ONLY a JSON array with exactly ONE command for player {MY_PLAYER_ID}.
Example: [{{"commandType":"GK_DISTRIBUTE","playerId":{MY_PLAYER_ID},"parameters":{{"target_player_id":1,"method":"THROW"}},"duration":0}}]
Return ONLY the JSON array, no text before or after."""

fallback_commands = build_fallback(GK_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="global.anthropic.claude-haiku-4-5-20251001-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=GK_CONFIG,
)

if __name__ == "__main__":
    app.run()
