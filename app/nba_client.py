"""ALL NBA data access lives here, so a broken endpoint or a switch to
another provider only touches this file."""
import httpx
from nba_api.live.nba.endpoints import scoreboard, playbyplay, boxscore

SCHEDULE_URL = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json"
HEADERS = {  # cdn.nba.com has rejected default headers before
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0",
    "Referer": "https://www.nba.com/",
}

def today_games() -> list[dict]:
    return scoreboard.ScoreBoard(timeout=20).get_dict()["scoreboard"]["games"]

def play_by_play(game_id: str) -> list[dict]:
    return playbyplay.PlayByPlay(game_id, timeout=20).get_dict()["game"]["actions"]

def box_score(game_id: str) -> dict:
    return boxscore.BoxScore(game_id, timeout=20).get_dict()["game"]

def season_schedule() -> list[dict]:
    """Flat list of games. Verify the JSON shape against the live feed."""
    data = httpx.get(SCHEDULE_URL, headers=HEADERS, timeout=30).json()
    out = []
    for day in data["leagueSchedule"]["gameDates"]:
        for g in day["games"]:
            out.append(g)
    return out


def team_roster(team_id: int) -> list[dict]:
    """Current roster via stats.nba.com (throttled; call rarely). Verify column names on first run."""
    from nba_api.stats.endpoints import commonteamroster
    df = commonteamroster.CommonTeamRoster(team_id=team_id, timeout=30).common_team_roster.get_data_frame()
    return df.to_dict("records")  # PLAYER_ID, PLAYER, NUM, POSITION, ...


def head_coach(team_tricode: str):
    """Head coach name for a team (stats.nba.com; throttled). Verify column names on first run."""
    from nba_api.stats.static import teams as _teams
    from nba_api.stats.endpoints import commonteamroster
    tid = next((t["id"] for t in _teams.get_teams() if t["abbreviation"] == team_tricode), None)
    if tid is None:
        return None
    df = commonteamroster.CommonTeamRoster(team_id=tid, timeout=30).coaches.get_data_frame()
    heads = df[df["COACH_TYPE"].str.contains("Head", na=False)]
    return None if heads.empty else heads.iloc[0]["COACH_NAME"]
