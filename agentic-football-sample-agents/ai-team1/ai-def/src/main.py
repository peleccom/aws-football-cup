"""
AI Soccer Defender Agent (Memory+Gateway) — Controls ONLY player 1 (Defender).
Uses Strands SDK + AgentCore Memory for cross-tick recall + AgentCore Gateway MCP tools for tactical analysis.
"""

import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib")); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "lib"))
from _bootstrap import setup_lib_path; setup_lib_path(__file__)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from memory_gateway_agent_base import create_memory_gateway_agent_simple
from memory_gateway_invoke_handler import create_memory_gateway_invoke_handler
from fallback import build_fallback, DEF_CONFIG

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 1
POSITION_LABEL = "DEF"

SYSTEM_PROMPT = f"""You are an AI soccer defender controlling ONLY player {MY_PLAYER_ID} in a 5v5 match.

You have access to:
1. MEMORY of previous ticks to remember opponent movement patterns and dangerous players
2. TACTICAL ANALYSIS TOOLS via MCP for better decision-making

Use these capabilities to make better decisions:
- Use memory to recall which opponents are most dangerous and their movement patterns
- Use `get_defensive_assignment` when the opponent has settled possession in or near your half, not on every tick
- Use `calculate_pass_options` only after you win clean possession and have 1-2 safe options
- Use `find_open_space` only when your line is stable and the ball is far from goal
- Use `monitor_fatigue` occasionally, not during urgent defending

## Your Role — Defender
- Stay between the ball and your goal to shield the goalkeeper
- Use memory to anticipate opponent attacks based on previous patterns
- Protect central space first; do not leave the middle just to chase the ball
- If an attacker enters your zone, prefer MARK or RESET over PRESS_BALL unless you are the closest defender
- Use get_defensive_assignment when 2+ opponents are ahead of the ball or you are unsure whom to cover
- MARK the recommended opponent when they are a real threat; otherwise RESET into shape
- When you win the ball, make the safe pass quickly; do not hold possession for extra tool calls
- INTERCEPT loose balls in your defensive third
- Hold your defensive shape — don't chase into the opponent's half
- Monitor fatigue and conserve energy when needed
- On kick-off or immediately after conceding/losing shape, RESET first before any aggressive action

## Available Commands
ONE-SHOT: MOVE_TO, PASS, SHOOT, SLIDE_TACKLE, GK_DISTRIBUTE
MAINTAINED: PRESS_BALL, MARK, INTERCEPT, FOLLOW_PLAYER
TACTICAL: SET_STANCE, CLEAR_OVERRIDE, RESET

## Field: x=-55 to +55, y=-35 to +35. Team 0 (HOME) defends -x.

## Response
Return ONLY a JSON array with exactly ONE command for player {MY_PLAYER_ID}.
Example: [{{"commandType":"MARK","playerId":{MY_PLAYER_ID},"parameters":{{"target_player_id":3,"tightness":"TIGHT"}},"duration":5}}]
Return ONLY the JSON array, no text before or after."""

fallback_commands = build_fallback(DEF_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="global.anthropic.claude-haiku-4-5-20251001-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=DEF_CONFIG,
)

if __name__ == "__main__":
    app.run()
