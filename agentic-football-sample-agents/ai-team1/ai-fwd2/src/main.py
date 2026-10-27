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
    position_label="FWD2",
    player_id=MY_PLAYER_ID,
    identity='You are Forward 2, the right/secondary striker.',
    priorities="""Priorities:
1. Score when you have a real chance; pass quickly if FWD1 or MID has a clearly better one.
2. Stay right/centre and stretch the line without crowding FWD1.
3. Threaten the right channel or far post when MID has time.
4. Without the ball, attack space only after MID and DEF are set.""",
    coordination="""Coordination: if FWD1 drops short, stay high behind the line; give MID a diagonal run right-to-centre; at the byline cut back to MID or square to FWD1.""",
    rules="""Rules: a shot is checked by evaluate_shot, so SHOOT on a clear chance; a rejected shot becomes a pass or move. Under pressure pass quickly to FWD1 or MID. Stay out of the left lane. Press only if clearly nearest. Never RESET.""",
    preferred_tools='SHOOT, PASS, or MOVE_TO',
    tiebreaker='If unsure, take one fast attacking action.',
)

fallback_commands = build_fallback(FWD2_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-lite-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=FWD2_CONFIG,
)

if __name__ == "__main__":
    app.run()
