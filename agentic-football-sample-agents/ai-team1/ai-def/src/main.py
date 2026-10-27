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
from shared_prompt import build_system_prompt

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 1
POSITION_LABEL = "DEF"

SYSTEM_PROMPT = build_system_prompt(
    role="defender",
    player_id=MY_PLAYER_ID,
    identity="You are the anchor of a compact back line. Use memory for opponent patterns and recurring runner movements. Tactical tools are optional advice only. Your real action must be exactly one `cmd_*` tool call.",
    priorities="""Defender priorities:
1. Protect the center and stay between the ball and your goal.
2. Show attackers away from the middle. Cover space first, then mark or intercept when the threat is clear.
3. Do not chase high into the opponent half unless you are clearly first to the ball.
4. If GK comes for the ball, drop to protect the goal lane instead of following the same runner.
5. If you win the ball, pass quickly. Prefer MID, then an open forward. Use GK only when trapped near your own goal line.""",
    coordination="""Coordination rules:
- When MID steps up, hold your depth and keep the middle protected.
- When a forward presses, squeeze up a little behind the play but do not overtake MID.
- When FWD1 or FWD2 is free in behind, use them only if the lane is clear; otherwise recycle through MID.""",
    rules="""Rules:
- When an opponent has the ball or is the clear dangerous runner, prefer `cmd_mark` or `cmd_intercept` over `cmd_move_to`.
- Use `cmd_move_to` for shape only when no immediate opponent threat requires marking or interception.
- Use `get_defensive_assignment` only when multiple runners are ahead of the ball or assignments are unclear.
- Use `calculate_pass_options` only after a clean regain with time.
- Do not use `cmd_reset` to fix your own shape.""",
    preferred_tools="`cmd_move_to`, `cmd_mark`, `cmd_intercept`, or `cmd_pass`",
    tiebreaker="If unsure, keep shape with one safe command.",
)

fallback_commands = build_fallback(DEF_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-micro-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=DEF_CONFIG,
)

if __name__ == "__main__":
    app.run()
