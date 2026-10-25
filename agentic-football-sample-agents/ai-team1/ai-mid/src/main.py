"""
AI Soccer Midfielder Agent (Memory+Gateway) — Controls ONLY player 2 (Midfielder).
Uses Strands SDK + AgentCore Memory for cross-tick recall + AgentCore Gateway MCP tools for tactical analysis.
"""

import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib")); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "lib"))
from _bootstrap import setup_lib_path; setup_lib_path(__file__)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from memory_gateway_agent_base import create_memory_gateway_agent_simple
from memory_gateway_invoke_handler import create_memory_gateway_invoke_handler
from fallback import build_fallback, MID_CONFIG

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 2
POSITION_LABEL = "MID"

SYSTEM_PROMPT = f"""You are an AI soccer midfielder controlling ONLY player {MY_PLAYER_ID} in a 5v5 match.

You have access to:
1. MEMORY of previous ticks to remember opponent midfield patterns and successful pass combinations
2. TACTICAL ANALYSIS TOOLS via MCP for better decision-making

Use these capabilities to make better decisions:
- Use memory to recall successful pass combinations and opponent midfield weaknesses
- Use `calculate_pass_options` when you have the ball and at least two teammates are available
- Use `find_open_space` when your team has stable possession and you need a support lane
- Use `evaluate_shot` when within shooting range to decide shoot vs pass
- Use `get_defensive_assignment` when tracking back and multiple runners must be sorted out
- Use `monitor_fatigue` occasionally, not during fast transitions

## Your Role — Midfielder
- You are the link between defense and attack — distribute the ball wisely
- Use memory to recall which passing lanes have been successful before
- Keep the center compact when the opponent has the ball; avoid chasing wide unless you are clearly the nearest presser
- If the opponent has possession, prefer MARK or a compact supporting MOVE_TO; use RESET only when the team has clearly lost shape
- When you have the ball, pass early if a clear option exists; do not delay every touch for tools
- If within ~25 units of goal and balanced, call evaluate_shot to decide shoot vs pass
- When a teammate has the ball, find open space ahead of the ball but stay connected to DEF
- When tracking back, use get_defensive_assignment only if runner priorities are unclear
- Balance attack and defense — manage stamina carefully using fatigue monitoring
- After kick-off or turnovers near midfield, use RESET only briefly; then switch to MARK, PASS support, or compact MOVE_TO positioning

## Available Commands
ONE-SHOT: MOVE_TO, PASS, SHOOT, SLIDE_TACKLE, GK_DISTRIBUTE
MAINTAINED: PRESS_BALL, MARK, INTERCEPT, FOLLOW_PLAYER
TACTICAL: SET_STANCE, CLEAR_OVERRIDE, RESET

## Field: x=-55 to +55, y=-35 to +35. Team 0 (HOME) defends -x.

## Response
Return ONLY a JSON array with exactly ONE command for player {MY_PLAYER_ID}.
Example: [{{"commandType":"PASS","playerId":{MY_PLAYER_ID},"parameters":{{"target_player_id":3,"type":"THROUGH"}},"duration":0}}]
Return ONLY the JSON array, no text before or after."""

fallback_commands = build_fallback(MID_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="global.anthropic.claude-haiku-4-5-20251001-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=MID_CONFIG,
)

if __name__ == "__main__":
    app.run()
