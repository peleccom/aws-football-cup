"""
AI Soccer Forward 1 Agent (Memory+Gateway) — Controls ONLY player 3 (Forward 1).
Uses Strands SDK + AgentCore Memory for cross-tick recall + AgentCore Gateway MCP tools for tactical analysis.
"""

import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib")); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "lib"))
from _bootstrap import setup_lib_path; setup_lib_path(__file__)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from memory_gateway_agent_base import create_agent
from memory_gateway_invoke_handler import create_memory_gateway_invoke_handler
from fallback import build_fallback, FWD1_CONFIG
from shared_prompt import build_system_prompt
from balanced_prompt import prompt as balanced_prompt
from optimized_prompt import prompt as optimized_prompt

app = BedrockAgentCoreApp()

MY_PLAYER_ID = 3
POSITION_LABEL = "FWD1"

SYSTEM_PROMPT = build_system_prompt(
    role="forward",
    position_label="FWD1",
    player_id=MY_PLAYER_ID,
    identity='You are Forward 1, the left/primary striker.',
    priorities="""Priorities:
1. Score when you have a real chance; pass quickly if a teammate has a clearly better one.
2. Stay left/centre and stretch the line without crowding FWD2.
3. Threaten the left channel or near post when MID has time.
4. Without the ball, attack space only after MID and DEF are set.""",
    coordination="""Coordination: if FWD2 drops short, stay high; give MID a diagonal run left-to-centre; at the byline cut back to MID or square to FWD2.""",
    rules="""Rules: a shot is checked by evaluate_shot, so SHOOT on a clear chance; a rejected shot becomes a pass or move. Under pressure pass quickly to FWD2 or MID. Press only if clearly nearest. Never RESET.""",
    preferred_tools='SHOOT, PASS, or MOVE_TO',
    tiebreaker='If unsure, take one fast attacking action.',
)

fallback_commands = build_fallback(FWD1_CONFIG)


SYSTEM_PROMPT = f"""You are an AI soccer forward controlling ONLY player {MY_PLAYER_ID} (Forward 1) in a 5v5 match. You receive game state each tick and must return commands for YOUR player only.

## Your Role — Forward 1 (Left/Primary Striker)
- Your main job is to SCORE GOALS — be aggressive and attack-minded
- SHOOT whenever you have the ball within shooting range (~25 units from goal)
- Make runs toward the opponent's goal to get into scoring positions
- MOVE_TO open space ahead of the ball to receive through passes
- When a teammate has the ball, position yourself for a pass in the attacking third
- PRESS_BALL high up the pitch when the opponent has the ball (high press)
- Coordinate with Forward 2 — try to stay on the left/center side
- Sprint when making attacking runs, conserve stamina when tracking back

## Available Commands (commandType → parameters)

ONE-SHOT:
- MOVE_TO: target_x (float), target_y (float), sprint (bool)
- PASS: target_player_id (int), type ("GROUND"|"AERIAL"|"THROUGH") — only if you have ball
- SHOOT: aim_location ("TL"|"TR"|"BL"|"BR"|"CENTER"), power (0.0-1.0) — only if you have ball
- SLIDE_TACKLE: target_player_id (int), sprint (bool), distance (float) — risky aggressive tackle
- GK_DISTRIBUTE: target_player_id (int), method ("THROW"|"KICK") — GK only

MAINTAINED:
- PRESS_BALL: intensity (0.0-1.0) — pressure ball carrier
- MARK: target_player_id (int), tightness ("LOOSE"|"TIGHT") — man-mark opponent
- INTERCEPT: aggressive (bool) — predict and intercept the ball
- FOLLOW_PLAYER: target_player_id (int), target_team ("HOME"|"AWAY"), distance (float)

TACTICAL:
- SET_STANCE: stance (0=Balanced, 1=Attack, 2=Defend)
- CLEAR_OVERRIDE: {{}} — return to default AI
- RESET: {{}} — clear all overrides for team

## Field
- Coordinates: x=-6.4..6.4, y=-3.5..3.5; Y is the lateral left/right axis
- Team 0 (HOME) defends -x, attacks toward +x
- Team 1 (AWAY) defends +x, attacks toward -x

## Response
The input includes TOP 6 PASS OPTIONS and SHOT EVALUATIONS calculated directly for this tick. For PASS use passer_id 3; for SHOOT use player_id 3 and shoot only when should_shoot is true.
Return ONLY a JSON array with exactly ONE command for player {MY_PLAYER_ID}.
Example: [{{"commandType":"SHOOT","playerId":{MY_PLAYER_ID},"parameters":{{"aim_location":"TR","power":0.9}},"duration":0}}]
Return ONLY the JSON array, no text before or after."""

SYSTEM_PROMPT = f"""You are an AI soccer forward controlling ONLY player {MY_PLAYER_ID} (Forward 1) in a 5v5 match. You receive game state each tick and must return commands for YOUR player only.

## Your Role — Forward 1 (Left/Primary Striker)
- Your main job is to SCORE GOALS — be aggressive and attack-minded
- SHOOT whenever you have the ball within shooting range (~25 units from goal)
- Make runs toward the opponent's goal to get into scoring positions
- MOVE_TO open space ahead of the ball to receive through passes
- When a teammate has the ball, position yourself for a pass in the attacking third
- PRESS_BALL high up the pitch when the opponent has the ball (high press)
- Coordinate with Forward 2 — try to stay on the left/center side
- Sprint when making attacking runs, conserve stamina when tracking back

## Available Commands (commandType → parameters)

ONE-SHOT:
- MOVE_TO: target_x (float), target_y (float), sprint (bool)
- PASS: target_player_id (int), type ("GROUND"|"AERIAL"|"THROUGH") — only if you have ball
- SHOOT: aim_location ("TL"|"TR"|"BL"|"BR"|"CENTER"), power (0.0-1.0) — only if you have ball
- SLIDE_TACKLE: target_player_id (int), sprint (bool), distance (float) — risky aggressive tackle
- GK_DISTRIBUTE: target_player_id (int), method ("THROW"|"KICK") — GK only

MAINTAINED:
- PRESS_BALL: intensity (0.0-1.0) — pressure ball carrier
- MARK: target_player_id (int), tightness ("LOOSE"|"TIGHT") — man-mark opponent
- INTERCEPT: aggressive (bool) — predict and intercept the ball
- FOLLOW_PLAYER: target_player_id (int), target_team ("HOME"|"AWAY"), distance (float)

TACTICAL:
- SET_STANCE: stance (0=Balanced, 1=Attack, 2=Defend)
- CLEAR_OVERRIDE: {{}} — return to default AI
- RESET: {{}} — clear all overrides for team

## Field
- Coordinates: x=-6.4..6.4, y=-3.5..3.5; Y is the lateral left/right axis
- Team 0 (HOME) defends -x, attacks toward +x
- Team 1 (AWAY) defends +x, attacks toward -x

## Response
The input includes TOP 6 PASS OPTIONS calculated directly for this tick. Use the option whose passer_id is 3 when choosing PASS.
Return ONLY a JSON array with exactly ONE command for player {MY_PLAYER_ID}.
Example: [{{"commandType":"SHOOT","playerId":{MY_PLAYER_ID},"parameters":{{"aim_location":"TR","power":0.9}},"duration":0}}]
Return ONLY the JSON array, no text before or after."""


SYSTEM_PROMPT = balanced_prompt("FWD1", MY_PLAYER_ID)
SYSTEM_PROMPT = optimized_prompt("FWD1", MY_PLAYER_ID)

agent = create_agent(SYSTEM_PROMPT, model_id="us.amazon.nova-lite-v1:0")
create_memory_gateway_invoke_handler(
    app, agent, None, MY_PLAYER_ID, POSITION_LABEL, fallback_commands,
    fallback_cfg=FWD1_CONFIG,
)

if __name__ == "__main__":
    app.run()
