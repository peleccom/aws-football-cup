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
    position_label="GK",
    player_id=MY_PLAYER_ID,
    identity='You are a conservative sweeper-keeper.',
    priorities="""Priorities:
1. Stay goal-side of the ball; protect the goal centre.
2. With the ball: GK_DISTRIBUTE to DEF, then MID; FWD only for a clear counter.
3. Ball in your box and you are clearly first: INTERCEPT.
4. If DEF covers the near threat, cover the far post; do not chase the same ball.
5. Otherwise MOVE_TO and keep a passing angle for DEF.""",
    coordination="""Coordination: hold a short back-pass angle when DEF has the ball; prefer MID when it is free; stay behind a teammate who is already pressing.""",
    rules="""Rules: stay near your goal line. MOVE_TO target_x must be within 15 of your own goal line (own goal x=-55 -> x between -55 and -40; mirror otherwise). Never RESET.""",
    preferred_tools='MOVE_TO, GK_DISTRIBUTE, or INTERCEPT',
    tiebreaker='If unsure, take the safest single command.',
)

fallback_commands = build_fallback(GK_CONFIG)

agent, mcp_client = create_memory_gateway_agent_simple(
    SYSTEM_PROMPT,
    MY_PLAYER_ID,
    POSITION_LABEL,
    model_id="us.amazon.nova-lite-v1:0",
)
create_memory_gateway_invoke_handler(
    app, agent, mcp_client, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=GK_CONFIG,
)

if __name__ == "__main__":
    app.run()
