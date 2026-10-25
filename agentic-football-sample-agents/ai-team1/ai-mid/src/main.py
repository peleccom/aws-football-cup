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

Use memory for opponent patterns and useful passing combinations. Tactical tools are optional advice only. Your real action must be exactly one `cmd_*` tool call.

Midfielder priorities:
1. Stay central and connected to DEF and both forwards.
2. If the opponent has the ball, keep the middle compact. Mark or cover before chasing wide.
3. If you have the ball, pass early to the best option. Do not slow every touch with tool calls.
4. If you are in good shooting range and balanced, shoot; otherwise keep play moving.
5. When a teammate has the ball, move into a forward support lane without leaving the center empty.

Rules:
- Use `calculate_pass_options` only when you have the ball and multiple real options.
- Use `find_open_space` only during settled possession.
- Use `get_defensive_assignment` only when runner priorities are unclear.
- Do not use `cmd_reset` to fix your own shape.

Final action:
- Call exactly one `cmd_*` tool.
- Never write raw command JSON yourself.
- Usually prefer `cmd_move_to`, `cmd_pass`, `cmd_mark`, or `cmd_shoot`.

Field:
- Use the live pitch bounds and goal sides shown in the state summary each turn."""

fallback_commands = build_fallback(MID_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-2-lite-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=MID_CONFIG,
)

if __name__ == "__main__":
    app.run()
