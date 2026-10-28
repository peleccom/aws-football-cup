"""Fallback command factory for ai-team1 with live pitch scaling."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from field_geometry import BASE_HALF_X, BASE_HALF_Y, get_goal_positions, get_pitch_bounds, scale_x, scale_y
from state import get_possession_info, holder_is_me, dist, _player_idx, _is_my_team, _possession_idx


@dataclass
class FallbackConfig:
    possession_action: str = "PASS"
    default_x_factor: float = 0.0
    default_x_ref: str = "my_goal"
    default_y: float | str = 0
    press_distance: float = 20.0
    press_intensity: float = 0.7
    press_duration: int = 3
    shoot_threshold: float = 25.0
    shoot_aim: str = "TR"
    shoot_power: float = 0.9
    advance_x_factor: float = 0.6
    advance_y: float = 0.0
    advance_sprint: bool = True
    support_x_factor: float = 0.5
    support_y: float = 0.0
    support_sprint: bool = True
    mark_threshold: float = 0.0
    mark_tightness: str = "TIGHT"
    pass_exclude_ids: list[int] = field(default_factory=list)
    default_stance: int = 0
    last_resort_command_type: str = "SET_STANCE"
    last_resort_params: dict = field(default_factory=lambda: {"stance": 0})
    last_resort_duration: int = 0


GK_CONFIG = FallbackConfig(
    possession_action="GK_DISTRIBUTE",
    default_x_factor=0.9, default_x_ref="my_goal", default_y="track_ball",
    default_stance=2,
    last_resort_command_type="SET_STANCE", last_resort_params={"stance": 2},
)

DEF_CONFIG = FallbackConfig(
    possession_action="PASS",
    pass_exclude_ids=[0],
    default_x_factor=0.6, default_x_ref="my_goal", default_y=0,
    mark_threshold=30.0, mark_tightness="TIGHT",
    default_stance=2,
    last_resort_command_type="SET_STANCE", last_resort_params={"stance": 2},
)

MID_CONFIG = FallbackConfig(
    possession_action="SHOOT_OR_PASS",
    default_x_factor=0.5, default_x_ref="ball_x", default_y="track_ball_30",
    press_distance=20.0, press_intensity=0.6,
    shoot_threshold=25.0, shoot_aim="TR", shoot_power=0.8,
    default_stance=0,
    last_resort_command_type="PRESS_BALL", last_resort_params={"intensity": 0.5},
    last_resort_duration=3,
)

FWD1_CONFIG = FallbackConfig(
    possession_action="SHOOT_OR_PASS",
    shoot_threshold=25.0,
    shoot_aim="TR", shoot_power=0.9,
    advance_x_factor=0.6, advance_y=-2.0, advance_sprint=True,
    support_x_factor=0.5, support_y=-2.0, support_sprint=True,
    default_x_factor=0.4, default_x_ref="opp_goal", default_y=-2.0,
    press_distance=20.0, press_intensity=0.7,
    default_stance=1,
    last_resort_command_type="PRESS_BALL", last_resort_params={"intensity": 0.6},
    last_resort_duration=3,
)

FWD2_CONFIG = FallbackConfig(
    possession_action="SHOOT_OR_PASS",
    shoot_threshold=25.0,
    shoot_aim="BL", shoot_power=0.9,
    advance_x_factor=0.6, advance_y=2.0, advance_sprint=True,
    support_x_factor=0.5, support_y=2.0, support_sprint=True,
    default_x_factor=0.4, default_x_ref="opp_goal", default_y=2.0,
    press_distance=20.0, press_intensity=0.7,
    default_stance=1,
    last_resort_command_type="PRESS_BALL", last_resort_params={"intensity": 0.6},
    last_resort_duration=3,
)


def build_last_resort(cfg: FallbackConfig, player_id: int) -> dict:
    return {
        "commandType": cfg.last_resort_command_type,
        "playerId": player_id,
        "parameters": dict(cfg.last_resort_params),
        "duration": cfg.last_resort_duration,
    }


def build_fallback(cfg: FallbackConfig) -> Callable[[dict, int, int], list[dict]]:
    def fallback_commands(game_state: dict, team_id: int, my_player_id: int) -> list[dict]:
        ball = game_state.get("ball", {})
        ball_pos = ball.get("position", {"x": 0, "y": 0})
        players = game_state.get("players", [])
        my_goal_x, opp_goal_x = get_goal_positions(game_state, team_id)
        _, half_x, _, half_y = get_pitch_bounds(game_state)

        me = next(
            (p for p in players if _player_idx(p) == my_player_id and _is_my_team(p, team_id)),
            None,
        )
        if not me:
            return [_cmd("SET_STANCE", my_player_id, team_id, {"stance": cfg.default_stance})]

        pos = me.get("position", {"x": 0, "y": 0})

        if holder_is_me(ball, players, team_id, my_player_id):
            return _on_ball(cfg, game_state, players, team_id, my_player_id, pos, my_goal_x, opp_goal_x, half_x, half_y)

        if cfg.mark_threshold > 0:
            opponents = [p for p in players if not _is_my_team(p, team_id)]
            if opponents:
                dangerous = min(opponents, key=lambda p: abs(p.get("position", {}).get("x", 0) - my_goal_x))
                if abs(dangerous.get("position", {}).get("x", 0) - my_goal_x) < scale_x(cfg.mark_threshold, half_x):
                    return [_cmd(
                        "MARK",
                        my_player_id,
                        team_id,
                        {"target_player_id": _player_idx(dangerous), "tightness": cfg.mark_tightness},
                        duration=3,
                    )]

        if cfg.possession_action in ("SHOOT_OR_ADVANCE",):
            _, _, we_have_ball = get_possession_info(ball, players, team_id)
            if we_have_ball:
                return [_cmd(
                    "MOVE_TO",
                    my_player_id,
                    team_id,
                    {"target_x": opp_goal_x * cfg.support_x_factor, "target_y": scale_y(cfg.support_y, half_y), "sprint": cfg.support_sprint},
                )]

        _, _, we_have_ball = get_possession_info(ball, players, team_id)
        if not we_have_ball and dist(pos, ball_pos) < scale_x(cfg.press_distance, half_x):
            return [_cmd("PRESS_BALL", my_player_id, team_id, {"intensity": cfg.press_intensity}, duration=cfg.press_duration)]

        tx, ty = _default_pos(cfg, my_goal_x, opp_goal_x, ball_pos, half_x, half_y)
        return [_cmd("MOVE_TO", my_player_id, team_id, {"target_x": tx, "target_y": ty, "sprint": False})]

    return fallback_commands


def _cmd(cmd_type: str, pid: int, tid: int, params: dict, duration: int = 0) -> dict:
    return {"commandType": cmd_type, "playerId": pid, "teamId": tid, "parameters": params, "duration": duration}


def _on_ball(cfg, game_state, players, team_id, my_player_id, pos, my_goal_x, opp_goal_x, half_x, half_y):
    if cfg.possession_action == "GK_DISTRIBUTE":
        teammates = [p for p in players if _is_my_team(p, team_id) and _player_idx(p) != my_player_id]
        if teammates:
            # Under pressure, use the safest build-out outlet rather than the
            # nearest forward: DEF first, then MID, then any available player.
            by_role = { _player_idx(player): player for player in teammates }
            target = next((by_role[player_id] for player_id in (1, 2) if player_id in by_role), None)
            if target is None:
                target = min(teammates, key=lambda p: dist(p.get("position", {}), pos))
            return [_cmd("GK_DISTRIBUTE", my_player_id, team_id, {"target_player_id": _player_idx(target), "method": "THROW"})]
        return [_cmd("GK_DISTRIBUTE", my_player_id, team_id, {"target_player_id": 1, "method": "THROW"})]

    if cfg.possession_action == "PASS":
        exclude = set(cfg.pass_exclude_ids) | {my_player_id}
        teammates = [p for p in players if _is_my_team(p, team_id) and _player_idx(p) not in exclude]
        if teammates:
            target = min(teammates, key=lambda p: dist(p.get("position", {}), pos))
            return [_cmd("PASS", my_player_id, team_id, {"target_player_id": _player_idx(target), "type": "GROUND"})]
        return [_cmd("PASS", my_player_id, team_id, {"target_player_id": 2, "type": "GROUND"})]

    shoot_threshold = scale_x(cfg.shoot_threshold, half_x)
    if cfg.possession_action == "SHOOT_OR_PASS":
        in_corner = abs(pos.get("y", 0)) >= scale_y(20.0, half_y)
        if not in_corner and abs(pos.get("x", 0) - opp_goal_x) < shoot_threshold:
            return [_cmd("SHOOT", my_player_id, team_id, {"aim_location": cfg.shoot_aim, "power": cfg.shoot_power})]
        forwards = [p for p in players if _is_my_team(p, team_id) and _player_idx(p) in (3, 4)]
        if forwards:
            target = min(forwards, key=lambda p: abs(p.get("position", {}).get("x", 0) - opp_goal_x))
            return [_cmd("PASS", my_player_id, team_id, {"target_player_id": _player_idx(target), "type": "GROUND"})]
        return [_cmd("PASS", my_player_id, team_id, {"target_player_id": 3, "type": "GROUND"})]

    if cfg.possession_action == "SHOOT_OR_ADVANCE":
        if abs(pos.get("x", 0) - opp_goal_x) < shoot_threshold:
            return [_cmd("SHOOT", my_player_id, team_id, {"aim_location": cfg.shoot_aim, "power": cfg.shoot_power})]
        return [_cmd(
            "MOVE_TO",
            my_player_id,
            team_id,
            {"target_x": opp_goal_x * cfg.advance_x_factor, "target_y": scale_y(cfg.advance_y, half_y), "sprint": cfg.advance_sprint},
        )]

    return [_cmd("SET_STANCE", my_player_id, team_id, {"stance": 0})]


def _default_pos(cfg, my_goal_x, opp_goal_x, ball_pos, half_x, half_y):
    if cfg.default_x_ref == "my_goal":
        tx = my_goal_x * cfg.default_x_factor
    elif cfg.default_x_ref == "opp_goal":
        tx = opp_goal_x * cfg.default_x_factor
    elif cfg.default_x_ref == "ball_x":
        tx = ball_pos.get("x", 0) * cfg.default_x_factor
    else:
        tx = 0

    if cfg.default_y == "track_ball":
        ty = max(-scale_y(10, half_y), min(scale_y(10, half_y), ball_pos.get("y", 0) * 0.5))
    elif cfg.default_y == "track_ball_30":
        ty = ball_pos.get("y", 0) * 0.3
    else:
        ty = scale_y(cfg.default_y, half_y)

    return tx, ty
