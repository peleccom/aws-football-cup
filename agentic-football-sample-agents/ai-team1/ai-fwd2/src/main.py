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
from shared_prompt import build_system_prompt

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 4
POSITION_LABEL = "FWD2"

SYSTEM_PROMPT = build_system_prompt(
    role="forward",
    player_id=MY_PLAYER_ID,
    identity="You are Forward 2, the right/secondary striker.\n\nUse memory for goalkeeper weaknesses and weak defensive zones. Shot quality is checked by the system. Your real action must be exactly one `cmd_*` tool call.",
    priorities="""Forward priorities:
1. Score when you have a real shooting chance.
2. If Forward 1 or MID has the better chance, pass quickly.
3. Stay right/center and stretch the line without crowding Forward 1.
4. When MID looks up with time, threaten the right channel or far-post lane.
5. Without the ball, attack space only after MID and DEF are set.""",
    coordination="""Coordination rules:
- If FWD1 drops short, stay high and attack the space behind.
- If MID carries the ball centrally, give a diagonal run from right to center.
- If you reach the byline or corner lane, look for a cutback to MID or a square pass to FWD1.""",
    rules="""Rules:
- Shot quality is checked by the system before any shot is sent. Choose `cmd_shoot` when you have a clear chance; if the check rejects it, a pass or move is sent instead.
- Under pressure, prefer a quick pass to FWD1 or MID over holding the ball.
- Do not drift into the left lane unless a move clearly carries you there.
- Do not spam front-foot pressing unless you are clearly the nearest player or a back-pass trigger is obvious.
- Do not use `cmd_reset` to fix your own shape.""",
    preferred_tools="`cmd_shoot`, `cmd_pass`, or `cmd_move_to`",
    tiebreaker="If unsure, choose one fast attacking action rather than stalling.",
)

fallback_commands = build_fallback(FWD2_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-micro-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=FWD2_CONFIG,
)

if __name__ == "__main__":
    app.run()
