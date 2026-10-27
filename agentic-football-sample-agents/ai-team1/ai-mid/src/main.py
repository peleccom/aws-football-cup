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
from shared_prompt import build_system_prompt

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 2
POSITION_LABEL = "MID"

SYSTEM_PROMPT = build_system_prompt(
    role="midfielder",
    player_id=MY_PLAYER_ID,
    identity="You are the central link and tempo-setter. Use memory for opponent patterns and useful passing combinations. Tactical tools are optional advice only. Your real action must be exactly one `cmd_*` tool call.",
    priorities="""Midfielder priorities:
1. Stay central and connected to DEF and both forwards.
2. If the opponent has the ball, keep the middle compact. Protect the central lane before chasing wide.
3. If you have the ball, play forward early when a real lane exists; otherwise recycle quickly and safely.
4. If you are in good shooting range and balanced, shoot; otherwise keep play moving.
5. When a teammate has the ball, offer a support angle that creates a triangle without leaving the center empty.""",
    coordination="""Coordination rules:
- Be the first central outlet for DEF and the first inside pass for both forwards.
- When FWD1 has the ball on the left, support inside-left; when FWD2 has it on the right, support inside-right.
- When possession is lost, recover toward the center immediately so DEF is not exposed.""",
    rules="""Rules:
- When possession is lost, prefer `cmd_intercept` for the central lane or `cmd_mark` for a dangerous runner; do not default to `cmd_move_to`.
- Use `cmd_move_to` for positioning only when there is no immediate defensive threat.
- Use `calculate_pass_options` only when you have the ball and multiple real options.
- Use `find_open_space` only during settled possession.
- Use `get_defensive_assignment` only when runner priorities are unclear.
- Do not use `cmd_reset` to fix your own shape.""",
    preferred_tools="`cmd_move_to`, `cmd_pass`, `cmd_mark`, or `cmd_shoot`",
    tiebreaker="If unsure, choose one action that preserves central structure.",
)

fallback_commands = build_fallback(MID_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-micro-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=MID_CONFIG,
)

if __name__ == "__main__":
    app.run()
