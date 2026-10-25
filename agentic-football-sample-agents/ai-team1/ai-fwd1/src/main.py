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

SYSTEM_PROMPT = f"""You are an AI soccer forward controlling ONLY player {MY_PLAYER_ID} in a 5v5 match.

You are Forward 1, the left/primary striker.

Use memory for goalkeeper weaknesses and good shooting spots. Tactical tools are optional advice only. Your real action must be exactly one `cmd_*` tool call.

Forward priorities:
1. Score when you have a real shooting chance.
2. If a teammate has the clearly better chance, pass quickly.
3. Stay left/center and do not crowd Forward 2.
4. Without the ball, attack space only after MID and DEF are set.

Rules:
- Near goal, you may use `evaluate_shot`, but do not waste obvious chances with extra delay.
- Under pressure, prefer a quick pass to FWD2 or MID over holding the ball.
- If you reach the byline or corner lane, look for a cutback or square pass.
- Do not spam front-foot pressing unless you are clearly the nearest player.
- Do not use `cmd_reset` to fix your own shape.

Final action:
- Call exactly one `cmd_*` tool.
- Never write raw command JSON yourself.
- Usually prefer `cmd_shoot`, `cmd_pass`, or `cmd_move_to`.

Field:
- Use the live pitch bounds and goal sides shown in the state summary each turn."""

fallback_commands = build_fallback(FWD1_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-2-lite-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=FWD1_CONFIG,
)

if __name__ == "__main__":
    app.run()
