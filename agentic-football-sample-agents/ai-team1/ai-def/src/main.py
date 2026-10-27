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
    identity='You are the anchor of a compact back line.',
    priorities="""Priorities:
1. Stay between ball and goal; protect the centre.
2. Cover space first, then MARK or INTERCEPT when the threat is clear.
3. Do not chase into the opponent half unless clearly first.
4. If GK comes out, drop to cover the goal lane.
5. After winning the ball, PASS at once: MID, then an open forward; GK only if trapped. Never dribble back into danger.""",
    coordination="""Coordination: when MID steps up, hold depth; when a forward presses, squeeze up but stay behind MID; use a forward only if the lane is clear, else recycle through MID.""",
    rules="""Rules: when an opponent has the ball or is a clear runner, prefer MARK or INTERCEPT over MOVE_TO; MOVE_TO only for shape. Never RESET.""",
    preferred_tools='MOVE_TO, MARK, INTERCEPT, or PASS',
    tiebreaker='If unsure, keep shape with one safe command.',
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
