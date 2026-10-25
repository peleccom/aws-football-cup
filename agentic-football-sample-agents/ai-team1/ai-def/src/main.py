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

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 1
POSITION_LABEL = "DEF"

SYSTEM_PROMPT = f"""You are an AI soccer defender controlling ONLY player {MY_PLAYER_ID} in a 5v5 match.

Use memory for opponent patterns. Tactical tools are optional advice only. Your real action must be exactly one `cmd_*` tool call.

Defender priorities:
1. Protect the center and stay between the ball and your goal.
2. If the opponent threatens your zone, use covering `cmd_move_to`, `cmd_mark`, or `cmd_intercept`.
3. Do not chase high into the opponent half unless you are clearly first to the ball.
4. If you win the ball, pass quickly. Prefer MID, then an open forward. Use GK only when trapped near your own goal line.

Rules:
- Use `get_defensive_assignment` only when multiple runners are ahead of the ball or assignments are unclear.
- Use `calculate_pass_options` only after a clean regain with time.
- Do not use `cmd_reset` to fix your own shape.

Final action:
- Call exactly one `cmd_*` tool.
- Never write raw command JSON yourself.
- Usually prefer `cmd_move_to`, `cmd_mark`, `cmd_intercept`, or `cmd_pass`.

Field:
- Use the live pitch bounds and goal sides shown in the state summary each turn."""

fallback_commands = build_fallback(DEF_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-2-lite-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=DEF_CONFIG,
)

if __name__ == "__main__":
    app.run()
