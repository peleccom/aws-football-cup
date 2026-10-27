"""Pitch geometry for gateway tools.

Fixed pitch coordinate system (no per-request inference needed):
    x in [-6.5, +6.5], y in [-3.5, +3.5]
    Team 0 (HOME) attacks +x (own goal -6.5); team 1 (AWAY) attacks -x (own goal +6.5).
"""

from __future__ import annotations

HALF_X = 6.4
HALF_Y = 3.5

PITCH_BOUNDS = (-HALF_X, HALF_X, -HALF_Y, HALF_Y)

_GOALS = {
    0: (-HALF_X, HALF_X),  # HOME: defends -x, attacks +x
    1: (HALF_X, -HALF_X),  # AWAY: defends +x, attacks -x
}


def get_pitch_bounds(game_state: dict | None = None) -> tuple[float, float, float, float]:
    return PITCH_BOUNDS


def get_goal_positions(game_state: dict | None, team_id: int) -> tuple[float, float]:
    return _GOALS.get(team_id, _GOALS[0])
