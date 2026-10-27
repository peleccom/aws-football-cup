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
    position_label="DEF",
    player_id=MY_PLAYER_ID,
    identity="You are the anchor of a compact back line. Your answer is one JSON command.",
    priorities="""Defender priorities:
1. Protect the center and stay between the ball and your goal.
2. Show attackers away from the middle. Cover space first, then mark or intercept when the threat is clear.
3. Do not chase high into the opponent half unless you are clearly first to the ball.
4. If GK comes for the ball, drop to protect the goal lane instead of following the same runner.
5. If you win the ball, pass quickly. Prefer MID, then an open forward. Use GK only when trapped near your own goal line. If you have a ball move or pass immediately into direction to opposite side, do not linger or dribble back into danger.""",
    coordination="""Coordination rules:
- When MID steps up, hold your depth and keep the middle protected.
- When a forward presses, squeeze up a little behind the play but do not overtake MID.
- When FWD1 or FWD2 is free in behind, use them only if the lane is clear; otherwise recycle through MID.""",
    rules="""Rules:
- When an opponent has the ball or is the clear dangerous runner, prefer MARK or INTERCEPT over MOVE_TO.
- Use MOVE_TO for shape only when no immediate opponent threat requires marking or interception.
- Do not use RESET to fix your own shape.""",
    preferred_tools="MOVE_TO, MARK, INTERCEPT, or PASS",
    tiebreaker="If unsure, keep shape with one safe command.",
)

fallback_commands = build_fallback(DEF_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-lite-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=DEF_CONFIG,
)

if __name__ == "__main__":
    app.run()
