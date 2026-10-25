"""Live pitch geometry helpers for gateway tools."""

from __future__ import annotations

from _state_utils import is_my_team, player_idx


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get_pitch_bounds(game_state: dict) -> tuple[float, float, float, float]:
    points = []
    for player in game_state.get("players", []):
        pos = player.get("position", {})
        points.append((_num(pos.get("x")), _num(pos.get("y"))))
    ball_pos = game_state.get("ball", {}).get("position", {})
    points.append((_num(ball_pos.get("x")), _num(ball_pos.get("y"))))

    max_x = max((abs(x) for x, _ in points), default=55.0)
    max_y = max((abs(y) for _, y in points), default=35.0)
    return (-(max_x + 0.5), max_x + 0.5, -(max_y + 0.5), max_y + 0.5)


def get_goal_positions(game_state: dict, team_id: int) -> tuple[float, float]:
    min_x, max_x, _, _ = get_pitch_bounds(game_state)
    half_x = max(abs(min_x), abs(max_x))
    players = game_state.get("players", [])

    my_gk = next((p for p in players if is_my_team(p, team_id) and player_idx(p) == 0), None)
    opp_gk = next((p for p in players if not is_my_team(p, team_id) and player_idx(p) == 0), None)
    if my_gk and opp_gk:
        my_gk_x = _num(my_gk.get("position", {}).get("x"))
        opp_gk_x = _num(opp_gk.get("position", {}).get("x"))
        if abs(my_gk_x - opp_gk_x) > 0.2:
            sign = -1.0 if my_gk_x < opp_gk_x else 1.0
            return (sign * half_x, -sign * half_x)

    if my_gk:
        my_gk_x = _num(my_gk.get("position", {}).get("x"))
        if abs(my_gk_x) > 0.2:
            sign = -1.0 if my_gk_x < 0 else 1.0
            return (sign * half_x, -sign * half_x)

    sign = -1.0 if team_id == 0 else 1.0
    return (sign * half_x, -sign * half_x)
