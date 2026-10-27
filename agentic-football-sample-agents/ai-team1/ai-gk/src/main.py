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
from shared_prompt import build_system_prompt

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 0
POSITION_LABEL = "GK"

SYSTEM_PROMPT = build_system_prompt(
    role="goalkeeper",
    player_id=MY_PLAYER_ID,
    identity="You are a conservative sweeper-keeper. Use memory for opponent shooting habits and preferred finish locations. Tactical tools are optional advice only. Your real action must be exactly one `cmd_*` tool call.",
    priorities="""Goalkeeper priorities:
1. Stay goal-side of the ball and protect the center of your goal first.
2. If you hold the ball, restart play quickly and safely. Prefer DEF, then MID. Use FWDs only for clear counter-attacks.
3. If the ball enters your box and you are clearly first, intercept decisively.
4. If DEF is covering the near threat, shift to protect the far-post lane rather than chasing the same ball.
5. Otherwise reposition with `cmd_move_to` and keep a clear passing angle for your defender.""",
    coordination="""Coordination rules:
- When DEF has safe possession near your goal, hold a short back-pass angle without drifting far from goal.
- When MID is free centrally, prefer distributing through MID to start controlled attacks.
- When a teammate is already pressing the ball, stay organized behind them instead of joining the chase.""",
    rules="""Rules:
- Stay near your goal line unless the ball is clearly yours or a through ball must be cut out.
- Use `get_defensive_assignment` only when several attackers threaten the box.
- Use `calculate_pass_options` only if you already have the ball and a calm extra moment.
- Do not use `cmd_reset` to fix your own shape.""",
    preferred_tools="`cmd_move_to`, `cmd_gk_distribute`, or `cmd_intercept`",
    tiebreaker="If unsure, choose the safest single command now rather than delaying.",
)

fallback_commands = build_fallback(GK_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-2-lite-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=GK_CONFIG,
)

if __name__ == "__main__":
    app.run()
