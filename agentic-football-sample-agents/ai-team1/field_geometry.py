"""Live pitch geometry helpers for ai-team1.

The workshop match site currently runs on a much smaller coordinate system than
the original sample prompts assumed. These helpers derive the live pitch bounds
and goal sides from the current game state so agents stop aiming for x=+/-55 on
an actual pitch that is closer to +/-7.
"""

from __future__ import annotations

BASE_HALF_X = 55.0
BASE_HALF_Y = 35.0


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _player_idx(player: dict) -> int:
    agent_id = player.get("agentId")
    if isinstance(agent_id, str):
        try:
            return int(agent_id.rsplit("_", 1)[-1])
        except (ValueError, IndexError):
            return 0
    return player.get("playerId", 0)


def _is_my_team(player: dict, team_id: int) -> bool:
    team_code = player.get("teamCode")
    if isinstance(team_code, str):
        return team_code.strip().lower() == ("home" if team_id == 0 else "away")
    return player.get("teamId") == team_id


def get_pitch_bounds(game_state: dict) -> tuple[float, float, float, float]:
    """Estimate live pitch bounds from the current state.

    The match payload does not always expose explicit field dimensions in the
    shapes used by this repo, so we infer them from the furthest live positions
    and add a small buffer for the goal line.
    """
    points = []
    for player in game_state.get("players", []):
        pos = player.get("position", {})
        points.append((_num(pos.get("x")), _num(pos.get("y"))))

    ball_pos = game_state.get("ball", {}).get("position", {})
    points.append((_num(ball_pos.get("x")), _num(ball_pos.get("y"))))

    max_x = max((abs(x) for x, _ in points), default=BASE_HALF_X)
    max_y = max((abs(y) for _, y in points), default=BASE_HALF_Y)

    half_x = round(max(1.0, max_x + 0.5), 1)
    half_y = round(max(1.0, max_y + 0.5), 1)
    return (-half_x, half_x, -half_y, half_y)


def get_goal_positions(game_state: dict, team_id: int) -> tuple[float, float]:
    """Infer (my_goal_x, opp_goal_x) from live goalkeeper positioning."""
    min_x, max_x, _, _ = get_pitch_bounds(game_state)
    half_x = max(abs(min_x), abs(max_x))

    players = game_state.get("players", [])
    my_gk = next(
        (
            p for p in players
            if _is_my_team(p, team_id) and _player_idx(p) == 0
        ),
        None,
    )
    opp_gk = next(
        (
            p for p in players
            if not _is_my_team(p, team_id) and _player_idx(p) == 0
        ),
        None,
    )

    if my_gk and opp_gk:
        my_gk_x = _num(my_gk.get("position", {}).get("x"))
        opp_gk_x = _num(opp_gk.get("position", {}).get("x"))
        if abs(my_gk_x - opp_gk_x) > 0.2:
            sign = -1.0 if my_gk_x < opp_gk_x else 1.0
            return (round(sign * half_x, 1), round(-sign * half_x, 1))

    if my_gk:
        my_gk_x = _num(my_gk.get("position", {}).get("x"))
        if abs(my_gk_x) > 0.2:
            sign = -1.0 if my_gk_x < 0 else 1.0
            return (round(sign * half_x, 1), round(-sign * half_x, 1))

    fallback_sign = -1.0 if team_id == 0 else 1.0
    return (round(fallback_sign * half_x, 1), round(-fallback_sign * half_x, 1))


def scale_x(value: float, half_x: float) -> float:
    return float(value) * (half_x / BASE_HALF_X)


def scale_y(value: float, half_y: float) -> float:
    return float(value) * (half_y / BASE_HALF_Y)
