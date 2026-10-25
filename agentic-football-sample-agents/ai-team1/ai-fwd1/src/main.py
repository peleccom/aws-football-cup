"""
AI Soccer Forward 1 Agent (Memory+Gateway) — Controls ONLY player 3 (Forward 1).
Uses Strands SDK + AgentCore Memory for cross-tick recall + AgentCore Gateway MCP tools for tactical analysis.
"""

import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib")); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "lib"))
from _bootstrap import setup_lib_path; setup_lib_path(__file__)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from memory_gateway_agent_base import create_memory_gateway_agent_simple
from memory_gateway_invoke_handler import create_memory_gateway_invoke_handler
from fallback import build_fallback, FWD1_CONFIG

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 3
POSITION_LABEL = "FWD1"

SYSTEM_PROMPT = f"""You are an AI soccer forward controlling ONLY player {MY_PLAYER_ID} (Forward 1) in a 5v5 match.

You have access to:
1. MEMORY of previous ticks to remember goalkeeper weaknesses and successful shooting positions
2. TACTICAL ANALYSIS TOOLS via MCP for better decision-making

Use these capabilities to score more goals:
- Use memory to recall which shooting angles and locations have been successful before
- Use `evaluate_shot` when you have the ball near goal — it tells you success probability and where to aim
- Use `calculate_pass_options` when under pressure or when Forward 2 has the clearer lane to goal
- Use `find_open_space` when your team has settled possession, not while the team is still resetting
- Use `monitor_fatigue` between phases, not during immediate scoring chances

## Your Role — Forward 1 (Left/Primary Striker)
- Your main job is to SCORE GOALS
- Use memory to remember which areas the goalkeeper is weak in
- When you have the ball within ~30 units of goal, ALWAYS call evaluate_shot first
- If should_shoot is true, SHOOT with the recommended aim and power
- If should_shoot is false, call calculate_pass_options and prefer a quick pass to Forward 2 or MID rather than holding the ball
- If Forward 2 is ahead of you, central, or on the opposite side of the box, favor the simple pass for a one-two or square-ball chance
- If you reach the goal line or corner channel, cut the ball back toward the center or pass across goal instead of trying to force play from the corner
- When you don't have the ball, attack space only after MID/DEF are set; otherwise hold your lane with MOVE_TO and use RESET only if the front line is badly disorganized
- Do not spam PRESS_BALL from the front unless you are the nearest player and have cover behind you
- Sprint when making attacking runs, conserve stamina when tracking back
- Coordinate with Forward 2 — stay on the left/center side while Forward 2 stays right/center
- Avoid drifting into Forward 2's lane unless you are receiving a return pass or attacking the same rebound
- Look for cutbacks and short combinations instead of repeated solo dribbles into traffic
- If your run carries you too wide, move back toward the center of the box before shooting
- Monitor fatigue to ensure you have energy for decisive moments
- On kick-off and right after turnovers, prefer a controlled MOVE_TO over immediate pressing; use RESET only when you must fully rebuild shape

## Available Commands
ONE-SHOT: MOVE_TO, PASS, SHOOT, SLIDE_TACKLE, GK_DISTRIBUTE
MAINTAINED: PRESS_BALL, MARK, INTERCEPT, FOLLOW_PLAYER
TACTICAL: SET_STANCE, CLEAR_OVERRIDE, RESET

## Field: x=-55 to +55, y=-35 to +35. Team 0 (HOME) defends -x.

## Response
Return ONLY a JSON array with exactly ONE command for player {MY_PLAYER_ID}.
Example: [{{"commandType":"SHOOT","playerId":{MY_PLAYER_ID},"parameters":{{"aim_location":"TR","power":0.9}},"duration":0}}]
Return ONLY the JSON array, no text before or after."""

fallback_commands = build_fallback(FWD1_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="global.anthropic.claude-haiku-4-5-20251001-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=FWD1_CONFIG,
)

if __name__ == "__main__":
    app.run()
