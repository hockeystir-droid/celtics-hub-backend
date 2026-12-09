"""Game list with opponent, coach, rest days and result, for the game-selection tool."""
from datetime import datetime
from .config import TEAM
from .db import conn

def games_meta():
    with conn() as c:
        gs = [dict(r) for r in c.execute(
            """SELECT game_id,start_utc,home,away,home_score,away_score FROM games
               WHERE status=3 AND (home=? OR away=?) AND home_score IS NOT NULL ORDER BY start_utc""", (TEAM, TEAM))]
        coaches = {r["team"]: r["name"] for r in c.execute("SELECT team,name FROM coaches")}
    out, prev = [], None
    for g in gs:
        home = g["home"] == TEAM
        opp = g["away"] if home else g["home"]
        us, them = (g["home_score"], g["away_score"]) if home else (g["away_score"], g["home_score"])
        d = (g["start_utc"] or "")[:10]
        rest = None
        if prev and d:
            rest = (datetime.fromisoformat(d).date() - datetime.fromisoformat(prev).date()).days - 1
        prev = d or prev
        out.append({"id": g["game_id"], "date": d, "opp": opp, "home": home, "us": us, "them": them,
                    "win": us > them, "margin": us - them, "rest": rest, "coach": coaches.get(opp, "")})
    return out
