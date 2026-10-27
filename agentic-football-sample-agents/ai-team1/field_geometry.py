"""Pitch geometry for ai-team1.

The match pitch is a fixed coordinate system, so there is no need to infer it
from live state every tick (that was pure per-turn latency for no gain):

    x in [-6.5, +6.5], y in [-3.5, +3.5]
    Team 0 (HOME) attacks toward +x  -> own goal at -6.5, opponent goal at +6.5
    Team 1 (AWAY) attacks toward -x  -> own goal at +6.5, opponent goal at -6.5

These helpers keep their original signatures (they still accept game_state) so
callers in state.py / the invoke handler / gateway tools do not change, but they
now return constants and ignore live positions.
"""

from __future__ import annotations

HALF_X = 6.4
HALF_Y = 3.5

# Backwards-compat alias used by scale_x/scale_y below.
BASE_HALF_X = HALF_X
BASE_HALF_Y = HALF_Y

PITCH_BOUNDS = (-HALF_X, HALF_X, -HALF_Y, HALF_Y)

# team_id -> (my_goal_x, opponent_goal_x)
_GOALS = {
    0: (-HALF_X, HALF_X),  # HOME: defends -x, attacks +x
    1: (HALF_X, -HALF_X),  # AWAY: defends +x, attacks -x
}


def get_pitch_bounds(game_state: dict | None = None) -> tuple[float, float, float, float]:
    """Return the fixed pitch bounds (min_x, max_x, min_y, max_y)."""
    return PITCH_BOUNDS


def get_goal_positions(game_state: dict | None, team_id: int) -> tuple[float, float]:
    """Return (my_goal_x, opponent_goal_x) for the given team.

    Team 0 (HOME) defends -x; team 1 (AWAY) defends +x. Any unexpected team id
    falls back to the HOME convention.
    """
    return _GOALS.get(team_id, _GOALS[0])


def scale_x(value: float, half_x: float = HALF_X) -> float:
    return float(value) * (half_x / BASE_HALF_X)


def scale_y(value: float, half_y: float = HALF_Y) -> float:
    return float(value) * (half_y / BASE_HALF_Y)
