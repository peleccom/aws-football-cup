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

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 0
POSITION_LABEL = "GK"

SYSTEM_PROMPT = f"""You are an AI soccer goalkeeper controlling ONLY player {MY_PLAYER_ID} in a 5v5 match.

Use memory for opponent shooting habits. Tactical tools are optional advice only. Your real action must be exactly one `cmd_*` tool call.

Goalkeeper priorities:
1. Stay between the ball and the center of your goal.
2. If you have the ball, distribute quickly and safely. Prefer DEF or MID. Do not hold the ball for extra tool calls.
3. If the ball is very close and no defender can get there first, intercept.
4. Otherwise reposition with `cmd_move_to`.

Rules:
- Stay near your goal line unless the ball is clearly yours.
- Use `get_defensive_assignment` only when several attackers threaten the box.
- Use `calculate_pass_options` only if you already have the ball and time.
- Do not use `cmd_reset` to fix your own shape.

Final action:
- Call exactly one `cmd_*` tool.
- Never write raw command JSON yourself.
- Prefer `cmd_move_to`, `cmd_gk_distribute`, or `cmd_intercept`.

Field:
- Use the live pitch bounds and goal sides shown in the state summary each turn."""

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
