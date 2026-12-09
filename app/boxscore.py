"""Builds the box score payload the Celtics Hub drawer expects."""
import json
import re
from .config import TEAM
from .db import conn

def _min(m):
    """'PT34M12.00S' -> '34'; passes through values that are already plain."""
    mm = re.match(r"PT(\d+)M", str(m or ""))
    return mm.group(1) if mm else str(m or "0")

def _pct(made, att):
    return 100.0 * made / att if att else 0.0

def build_boxscore(game_id: str):
    with conn() as c:
        g = c.execute("SELECT * FROM games WHERE game_id=?", (game_id,)).fetchone()
        if not g:
            return None
        pg = [dict(r) for r in c.execute(
            """SELECT g.person_id, g.player, g.team, g.minutes, g.pts, g.reb, g.ast, g.stl, g.blk,
                      g.fgm, g.fga, g.fg3m, g.fg3a, g.tov, g.pm, p.jersey, p.position
               FROM player_games g LEFT JOIN players p ON p.person_id = g.person_id
               WHERE g.game_id=? AND g.minutes IS NOT NULL""", (game_id,))]
    home = g["home"] == TEAM
    opp = g["away"] if home else g["home"]
    us, them = (g["home_score"], g["away_score"]) if home else (g["away_score"], g["home_score"])

    quarters = None
    try:
        per = json.loads(g["periods"] or "{}")
        a, b = (per.get("home"), per.get("away")) if home else (per.get("away"), per.get("home"))
        if a and b and len(a) >= 4 and len(b) >= 4:
            quarters = [x or 0 for x in a[:4]] + [x or 0 for x in b[:4]]
    except (ValueError, TypeError):
        pass

    def side(team):
        rows = [r for r in pg if r["team"] == team]
        t = lambda k: sum(r[k] or 0 for r in rows)
        return {"fgm": t("fgm"), "fga": t("fga"), "fg3m": t("fg3m"), "fg3a": t("fg3a"),
                "reb": t("reb"), "ast": t("ast"), "tov": t("tov")}
    b, o = side(TEAM), side(opp)

    stats = []
    def add(label, bv, ov, fmt, lower_better=False):
        tot = bv + ov
        pct = 50.0 if not tot else 100.0 * (ov if lower_better else bv) / tot
        stats.append({"label": label, "bos": fmt(bv), "opp": fmt(ov), "pct": round(pct, 1)})
    p1 = lambda v: f"{v:.1f}%"
    add("Field Goal %", _pct(b["fgm"], b["fga"]), _pct(o["fgm"], o["fga"]), p1)
    add("3-Point %", _pct(b["fg3m"], b["fg3a"]), _pct(o["fg3m"], o["fg3a"]), p1)
    add("Rebounds", b["reb"], o["reb"], str)
    add("Assists", b["ast"], o["ast"], str)
    add("Turnovers", b["tov"], o["tov"], str, lower_better=True)

    players = [{
        "id": r["person_id"], "name": r["player"], "jersey": r["jersey"], "position": r["position"],
        "min": _min(r["minutes"]), "pts": r["pts"] or 0, "reb": r["reb"] or 0, "ast": r["ast"] or 0,
        "stl": r["stl"] or 0, "blk": r["blk"] or 0,
        "fg": f'{r["fgm"] or 0}-{r["fga"] or 0}', "tp": f'{r["fg3m"] or 0}-{r["fg3a"] or 0}',
        "pm": f'{(r["pm"] or 0):+d}',
    } for r in sorted((r for r in pg if r["team"] == TEAM), key=lambda r: -(r["pts"] or 0))]

    return {
        "id": game_id, "date": (g["start_utc"] or "")[:10], "opp": opp, "home": home,
        "us": us, "them": them, "status": "Live" if g["status"] == 2 else "Final",
        "live": g["status"] == 2, "quarters": quarters, "teamStats": stats, "players": players,
        "available": bool(players),
    }
