"""Helpers for reading football game-state payloads in gateway tools.

Supports both the legacy payload shape (playerId/teamId) and the newer match
site shape (agentId/teamCode).
"""


def player_idx(player: dict) -> int:
    agent_id = player.get("agentId")
    if isinstance(agent_id, str):
        try:
            return int(agent_id.rsplit("_", 1)[-1])
        except (ValueError, IndexError):
            return -1
    return player.get("playerId", -1)


def is_my_team(player: dict, team_id: int) -> bool:
    team_code = player.get("teamCode")
    if isinstance(team_code, str):
        return team_code.strip().lower() == ("home" if team_id == 0 else "away")
    return player.get("teamId") == team_id


def split_players(game_state: dict, team_id: int, player_id: int):
    players = game_state.get("players", [])
    me = None
    teammates = []
    opponents = []

    for player in players:
        same_team = is_my_team(player, team_id)
        pid = player_idx(player)
        if same_team and pid == player_id:
            me = player
        elif same_team:
            teammates.append(player)
        else:
            opponents.append(player)

    return me, teammates, opponents
