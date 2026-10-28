"""
AI Soccer Midfielder Agent (Memory+Gateway) — Controls ONLY player 2 (Midfielder).
Uses Strands SDK + AgentCore Memory for cross-tick recall + AgentCore Gateway MCP tools for tactical analysis.
"""

import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib")); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "lib"))
from _bootstrap import setup_lib_path; setup_lib_path(__file__)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from memory_gateway_agent_base import create_agent
from memory_gateway_invoke_handler import create_memory_gateway_invoke_handler
from fallback import build_fallback, MID_CONFIG
from shared_prompt import build_system_prompt
from balanced_prompt import prompt as balanced_prompt
from optimized_prompt import prompt as optimized_prompt

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 2
POSITION_LABEL = "MID"

SYSTEM_PROMPT = build_system_prompt(
    role="midfielder",
    position_label="MID",
    player_id=MY_PLAYER_ID,
    identity='You are the central link and tempo-setter.',
    priorities="""Priorities:
1. Stay central, connected to DEF and both forwards.
2. Opponent has the ball: keep the middle compact before chasing wide.
3. You have the ball: play forward early if a lane exists, else recycle safely.
4. In good shooting range and balanced: shoot.
5. Teammate has the ball: offer a triangle angle without emptying the centre.""",
    coordination="""Coordination: be the first outlet for DEF and the first inside pass for the forwards; support inside-left for FWD1, inside-right for FWD2; recover to the centre when possession is lost.""",
    rules="""Rules: after losing the ball prefer INTERCEPT (central lane) or MARK (dangerous runner) over MOVE_TO; MOVE_TO only without a defensive threat. Never RESET.""",
    preferred_tools='MOVE_TO, PASS, MARK, or SHOOT',
    tiebreaker='If unsure, keep the central structure.',
)

fallback_commands = build_fallback(MID_CONFIG)
SYSTEM_PROMPT = balanced_prompt("MID", MY_PLAYER_ID)
SYSTEM_PROMPT = optimized_prompt("MID", MY_PLAYER_ID)

agent = create_agent(SYSTEM_PROMPT, model_id="us.amazon.nova-micro-v1:0")
create_memory_gateway_invoke_handler(
    app, agent, None, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=MID_CONFIG,
)

if __name__ == "__main__":
    app.run()
