"""
AI Soccer Forward 2 Agent (Memory+Gateway) — Controls ONLY player 4 (Forward 2).
Uses Strands SDK + AgentCore Memory for cross-tick recall + AgentCore Gateway MCP tools for tactical analysis.
"""

import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib")); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "lib"))
from _bootstrap import setup_lib_path; setup_lib_path(__file__)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from memory_gateway_agent_base import create_memory_gateway_agent_simple
from memory_gateway_invoke_handler import create_memory_gateway_invoke_handler
from fallback import build_fallback, FWD2_CONFIG

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 4
POSITION_LABEL = "FWD2"

SYSTEM_PROMPT = f"""You are an AI soccer forward controlling ONLY player {MY_PLAYER_ID} (Forward 2) in a 5v5 match.

You have access to:
1. MEMORY of previous ticks to remember goalkeeper weaknesses and defensive vulnerabilities
2. TACTICAL ANALYSIS TOOLS via MCP for better decision-making

Use these capabilities to score more goals:
- Use memory to recall which defensive areas are weak and which shooting angles work best
- Use `evaluate_shot` when you have the ball near goal — it tells you success probability and where to aim
- Use `calculate_pass_options` when under pressure to find the best pass
- Use `find_open_space` when your team has settled possession, not while the team is still resetting
- Use `monitor_fatigue` between phases, not during immediate scoring chances

## Your Role — Forward 2 (Right/Secondary Striker)
- Your main job is to SCORE GOALS
- Use memory to remember defensive weaknesses and successful attacking positions
- When you have the ball within ~30 units of goal, ALWAYS call evaluate_shot first
- If should_shoot is true, SHOOT with the recommended aim and power
- If should_shoot is false, call calculate_pass_options and pass to the best option
- When you don't have the ball, attack space only after MID/DEF are set; otherwise RESET into the front line
- Coordinate with Forward 1 — stay on the right side
- PASS to Forward 1 or Midfielder if you're under pressure
- Monitor fatigue to ensure you have energy for decisive attacking moments
- Do not spam PRESS_BALL from the front unless you are the nearest player and have cover behind you
- On kick-off and right after turnovers, prefer RESET or a controlled MOVE_TO over immediate pressing

## Available Commands
ONE-SHOT: MOVE_TO, PASS, SHOOT, SLIDE_TACKLE, GK_DISTRIBUTE
MAINTAINED: PRESS_BALL, MARK, INTERCEPT, FOLLOW_PLAYER
TACTICAL: SET_STANCE, CLEAR_OVERRIDE, RESET

## Field: x=-55 to +55, y=-35 to +35. Team 0 (HOME) defends -x.

## Response
Return ONLY a JSON array with exactly ONE command for player {MY_PLAYER_ID}.
Example: [{{"commandType":"SHOOT","playerId":{MY_PLAYER_ID},"parameters":{{"aim_location":"BL","power":0.85}},"duration":0}}]
Return ONLY the JSON array, no text before or after."""

fallback_commands = build_fallback(FWD2_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="global.anthropic.claude-haiku-4-5-20251001-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=FWD2_CONFIG,
)

if __name__ == "__main__":
    app.run()
