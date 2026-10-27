"""Shared prompt skeleton for the Team 1 position agents.

The model returns its action as a JSON array (no tool calls), the same output
contract as the balanced team. Command names and parameters are defined once
here so every position describes them identically.
"""

# Every command with its parameters and meaning. A position only sees the
# subset in POSITION_COMMANDS, so it cannot choose an action outside its role.
COMMAND_DEFS = {
    "MOVE_TO": "MOVE_TO: target_x (float), target_y (float), sprint (bool)",
    "PASS": 'PASS: target_player_id (int), type ("GROUND"|"AERIAL"|"THROUGH") — only if you have the ball',
    "SHOOT": 'SHOOT: aim_location ("TL"|"TR"|"BL"|"BR"|"CENTER"), power (0.0-1.0) — only if you have the ball',
    "SLIDE_TACKLE": "SLIDE_TACKLE: target_player_id (int), sprint (bool), distance (float) — risky aggressive tackle",
    "GK_DISTRIBUTE": 'GK_DISTRIBUTE: target_player_id (int), method ("THROW"|"KICK") — goalkeeper with the ball only',
    "PRESS_BALL": "PRESS_BALL: intensity (0.0-1.0) — pressure ball carrier",
    "MARK": 'MARK: target_player_id (int), tightness ("LOOSE"|"TIGHT") — man-mark opponent',
    "INTERCEPT": "INTERCEPT: aggressive (bool) — predict and intercept the ball",
    "FOLLOW_PLAYER": 'FOLLOW_PLAYER: target_player_id (int), target_team ("HOME"|"AWAY"), distance (float) — shadow a specific player',
    "SET_STANCE": "SET_STANCE: stance (0=Balanced, 1=Attack, 2=Defend)",
    "CLEAR_OVERRIDE": "CLEAR_OVERRIDE: {} — return to default AI",
}

# Balanced-team grouping: ONE-SHOT acts once, MAINTAINED persists until changed,
# TACTICAL sets behaviour.
COMMAND_GROUPS = {
    "ONE-SHOT": ["MOVE_TO", "PASS", "SHOOT", "SLIDE_TACKLE", "GK_DISTRIBUTE"],
    "MAINTAINED": ["PRESS_BALL", "MARK", "INTERCEPT", "FOLLOW_PLAYER"],
    "TACTICAL": ["SET_STANCE", "CLEAR_OVERRIDE"],
}

# Command set per position (player id -> allowed commandTypes).
# RESET is intentionally excluded: it clears overrides for the whole team.
POSITION_COMMANDS = {
    "GK":   ["MOVE_TO", "GK_DISTRIBUTE", "INTERCEPT", "PRESS_BALL", "SET_STANCE", "CLEAR_OVERRIDE"],
    "DEF":  ["MOVE_TO", "PASS", "SLIDE_TACKLE", "MARK", "INTERCEPT", "PRESS_BALL", "SET_STANCE", "CLEAR_OVERRIDE"],
    "MID":  ["MOVE_TO", "PASS", "SHOOT", "SLIDE_TACKLE", "MARK", "INTERCEPT", "PRESS_BALL", "FOLLOW_PLAYER", "SET_STANCE", "CLEAR_OVERRIDE"],
    "FWD1": ["MOVE_TO", "PASS", "SHOOT", "PRESS_BALL", "FOLLOW_PLAYER", "SET_STANCE", "CLEAR_OVERRIDE"],
    "FWD2": ["MOVE_TO", "PASS", "SHOOT", "PRESS_BALL", "FOLLOW_PLAYER", "SET_STANCE", "CLEAR_OVERRIDE"],
}


def command_spec(position_label: str) -> str:
    """Command list for one position only, grouped as in the balanced team."""
    allowed = set(POSITION_COMMANDS.get(position_label.upper(), list(COMMAND_DEFS)))
    lines = ["## Your commands (commandType -> parameters)"]
    for group, names in COMMAND_GROUPS.items():
        members = [n for n in names if n in allowed]
        if not members:
            continue
        lines.append(f"{group}:")
        lines += [f"- {COMMAND_DEFS[n]}" for n in members]
    return "\n".join(lines)


RESPONSE_FORMAT = """## Response
Return ONLY a JSON array with exactly ONE command for your player, for example:
[{"commandType":"MOVE_TO","parameters":{"target_x":10.0,"target_y":0.0,"sprint":false},"duration":0}]
No text before or after the JSON."""

# Gateway analysis tools. Each position may call ONLY the tools listed for it in
# POSITION_ANALYSIS: the handler registers just those on the model, and the
# prompt describes just those. The goalkeeper and defenders never evaluate shots.
ANALYSIS_SPEC = {
    "evaluate_shot": "should_shoot, success_probability, recommended_aim, recommended_power. REQUIRED before any SHOOT: only shoot when should_shoot is true, and use recommended_aim and recommended_power.",
    "calculate_pass_options": "pass success chance for each teammate. Use it to choose the PASS or GK_DISTRIBUTE target.",
    "find_open_space": "best open grid point in a zone (\"attack\", \"midfield\" or \"defense\"; zone is optional). Use recommended_position as a MOVE_TO target.",
    "get_defensive_assignment": "opponents ranked by threat. Use it to choose a MARK target.",
}
POSITION_ANALYSIS = {
    "GK": ["get_defensive_assignment", "calculate_pass_options"],
    "DEF": ["get_defensive_assignment", "calculate_pass_options"],
    "MID": ["calculate_pass_options", "find_open_space", "evaluate_shot"],
    "FWD1": ["evaluate_shot", "calculate_pass_options", "find_open_space"],
    "FWD2": ["evaluate_shot", "calculate_pass_options", "find_open_space"],
}


def analysis_spec(position_label: str) -> str:
    """Prompt section describing the analysis tools this position may call."""
    names = POSITION_ANALYSIS.get(position_label.upper(), [])
    if not names:
        return ""
    lines = ["## Analysis tools (you may call these; they are the only tools you have)"]
    lines += [f"- {n}(): {ANALYSIS_SPEC[n]}" for n in names]
    lines += [
        "The tools already know the current match state; pass only the arguments shown.",
        "Call every tool you need in ONE step (in parallel), at most once each, then answer with the JSON command only. If a tool is unavailable, choose from the state summary alone.",
    ]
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
    return f"""You are an AI soccer {role} controlling ONLY player {player_id} in a 5v5 match. You receive the game state each tick and must return ONE command for your player.

{identity}

{priorities}

{coordination}

{rules}

{command_spec(position_label)}

{analysis_spec(position_label)}

Final action:
- Choose one command from your list. Usually prefer {preferred_tools}.
- {tiebreaker}

Field:
- The pitch is fixed: x=-55..55 and y=-35..35. Follow the goal side and attack direction in the state summary.

{RESPONSE_FORMAT}"""
