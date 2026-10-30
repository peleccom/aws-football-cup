"""Shared prompt skeleton for the Team 1 position agents.

The model returns its action as a JSON array (no tool calls), the same output
contract as the balanced team. Command names and parameters are defined once
here so every position describes them identically.
"""

# Every command with its parameters and meaning. A position only sees the
# subset in POSITION_COMMANDS, so it cannot choose an action outside its role.
COMMAND_DEFS = {
    "MOVE_TO": "MOVE_TO: target_x, target_y, sprint(bool)",
    "PASS": 'PASS: target_player_id, type("GROUND"|"AERIAL"|"THROUGH") [holder only]',
    "SHOOT": 'SHOOT: aim_location("TL"|"TR"|"BL"|"BR"|"CENTER"), power(0-1) [holder only]',
    "SLIDE_TACKLE": "SLIDE_TACKLE: target_player_id, sprint(bool), distance [risky]",
    "GK_DISTRIBUTE": 'GK_DISTRIBUTE: target_player_id, method("THROW"|"KICK") [GK with ball only]',
    "PRESS_BALL": "PRESS_BALL: intensity(0-1)",
    "MARK": 'MARK: target_player_id, tightness("LOOSE"|"TIGHT")',
    "INTERCEPT": "INTERCEPT: aggressive(bool)",
    "FOLLOW_PLAYER": 'FOLLOW_PLAYER: target_player_id, target_team("HOME"|"AWAY"), distance',
    "SET_STANCE": "SET_STANCE: stance(0=Balanced,1=Attack,2=Defend)",
    "CLEAR_OVERRIDE": "CLEAR_OVERRIDE: {}",
}

# ONE-SHOT acts once, MAINTAINED persists until changed, TACTICAL sets behaviour.
COMMAND_GROUPS = {
    "One-shot": ["MOVE_TO", "PASS", "SHOOT", "SLIDE_TACKLE", "GK_DISTRIBUTE"],
    "Maintained": ["PRESS_BALL", "MARK", "INTERCEPT", "FOLLOW_PLAYER"],
    "Tactical": ["SET_STANCE", "CLEAR_OVERRIDE"],
}

# Command set per position (player id -> allowed commandTypes).
# RESET is intentionally excluded: it clears overrides for the whole team.
POSITION_COMMANDS = {
    "GK":   ["MOVE_TO", "GK_DISTRIBUTE", "SHOOT", "INTERCEPT", "PRESS_BALL", "SET_STANCE", "CLEAR_OVERRIDE"],
    "DEF":  ["MOVE_TO", "PASS", "SHOOT", "SLIDE_TACKLE", "MARK", "INTERCEPT", "PRESS_BALL", "SET_STANCE", "CLEAR_OVERRIDE"],
    "MID":  ["MOVE_TO", "PASS", "SHOOT", "SLIDE_TACKLE", "MARK", "INTERCEPT", "PRESS_BALL", "FOLLOW_PLAYER", "SET_STANCE", "CLEAR_OVERRIDE"],
    "FWD1": ["MOVE_TO", "PASS", "SHOOT", "PRESS_BALL", "FOLLOW_PLAYER", "SET_STANCE", "CLEAR_OVERRIDE"],
    "FWD2": ["MOVE_TO", "PASS", "SHOOT", "PRESS_BALL", "FOLLOW_PLAYER", "SET_STANCE", "CLEAR_OVERRIDE"],
}


def command_spec(position_label: str) -> str:
    """Command list for one position only, grouped."""
    allowed = set(POSITION_COMMANDS.get(position_label.upper(), list(COMMAND_DEFS)))
    lines = ["Commands (commandType: parameters):"]
    for group, names in COMMAND_GROUPS.items():
        members = [COMMAND_DEFS[n] for n in names if n in allowed]
        if members:
            lines.append(f"{group}: " + "; ".join(members))
    return "\n".join(lines)


RESPONSE_FORMAT = """Answer with ONLY a JSON array of exactly ONE command, no other text, never <thinking>.
Shape: [{"commandType":"<one command from your list>","parameters":{<its parameters>},"duration":0}]"""

# Gateway analysis tools. Each position may call ONLY the tools listed for it in
# POSITION_ANALYSIS: the handler registers just those on the model, and the
# prompt describes just those. The goalkeeper and defenders never evaluate shots.
ANALYSIS_SPEC = {
    "evaluate_shot": "should_shoot, recommended_aim/power. Call before any SHOOT; shoot only if should_shoot, using its aim and power.",
    "calculate_pass_options": "pass success per teammate. Pick the PASS/GK_DISTRIBUTE target.",
    "find_open_space": 'open point; optional zone "attack"|"midfield"|"defense". Use recommended_position for MOVE_TO.',
    "get_defensive_assignment": "opponents ranked by threat. Pick the MARK target.",
}
POSITION_ANALYSIS = {
    "GK": ["get_defensive_assignment", "calculate_pass_options"],
    "DEF": ["get_defensive_assignment", "calculate_pass_options"],
    "MID": ["calculate_pass_options", "find_open_space", "evaluate_shot"],
    "FWD1": ["evaluate_shot", "calculate_pass_options", "find_open_space"],
    "FWD2": ["evaluate_shot", "calculate_pass_options", "find_open_space"],
}


# Wording that replaces ANALYSIS_SPEC for one position. The goalkeeper cannot MARK, and
# when its tool result said "mark" the model answered MARK and the command was dropped.
ANALYSIS_SPEC_OVERRIDE = {
    ("GK", "get_defensive_assignment"): "opponents ranked by threat. You cannot MARK: use it only to decide where to stand or whether to INTERCEPT.",
}


def analysis_spec(position_label: str) -> str:
    """Prompt section describing the analysis tools this position may call."""
    names = POSITION_ANALYSIS.get(position_label.upper(), [])
    if not names:
        return ""
    lines = ["Tools (no arguments needed; state is supplied):"]
    lines += [f"- {n}: {ANALYSIS_SPEC_OVERRIDE.get((position_label.upper(), n), ANALYSIS_SPEC[n])}" for n in names]
    lines.append("The tick includes PASS OPTIONS FOR CURRENT PLAYER, SHOT EVALUATION FOR CURRENT PLAYER, and OPEN SPACE FOR CURRENT PLAYER, all calculated directly. Use them when relevant.")
    lines.append("Call the tools you need in ONE step, each at most once, then answer. Skip tools when the move is obvious.")
    return "\n".join(lines)


def build_system_prompt(
    *,
    role: str,
    position_label: str,
    player_id: int,
    identity: str,
    priorities: str,
    coordination: str,
    rules: str,
    preferred_tools: str,
    tiebreaker: str,
) -> str:
    """Build the common system prompt around position-specific guidance.

    ``preferred_tools`` names the commands this position should favour (plain
    command names, e.g. "MOVE_TO, PASS").
    """
    return f"""You are an AI soccer {role} controlling ONLY player {player_id} in a 5v5 match. Each tick return ONE command for your player.
{identity}
{priorities}
{coordination}
{rules}
{command_spec(position_label)}
{analysis_spec(position_label)}
Prefer {preferred_tools}. {tiebreaker}
    Pitch x=-6.4..6.4, y=-3.5..3.5; use the goal side and attack direction in the state.
{RESPONSE_FORMAT}"""
