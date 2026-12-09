import asyncio, json
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from .config import ALLOWED_ORIGINS, TEAM
from .db import init_db, conn
from . import poller, reddit
from .boxscore import build_boxscore
from .meta import games_meta

@asynccontextmanager
async def lifespan(app):
    init_db()
    tasks = [asyncio.create_task(f()) for f in
             (poller.live_loop, poller.schedule_loop, poller.roster_loop, poller.backfill_loop, poller.coach_loop, reddit.reddit_loop)]
    yield
    for t in tasks: t.cancel()

app = FastAPI(title="Celtics Hub API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["GET"])

def rows(sql, args=()):
    with conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]

@app.get("/home")
def home():
    leaders = {}
    for key, col in (("PTS", "pts"), ("REB", "reb"), ("AST", "ast")):
        leaders[key] = rows(f"""SELECT person_id AS id, player, ROUND(AVG({col}),1) AS value, COUNT(*) AS gp
            FROM player_games WHERE team=? GROUP BY person_id
            HAVING gp>=3 ORDER BY value DESC LIMIT 3""", (TEAM,))
    recent = rows("""SELECT * FROM games WHERE status=3 AND (home=? OR away=?)
        ORDER BY start_utc DESC LIMIT 5""", (TEAM, TEAM))
    upcoming = rows("""SELECT * FROM games WHERE status=1 AND (home=? OR away=?)
        ORDER BY start_utc ASC LIMIT 5""", (TEAM, TEAM))
    latest = rows("""SELECT * FROM games WHERE (home=? OR away=?) AND status IN (2,3)
        ORDER BY CASE status WHEN 2 THEN 0 ELSE 1 END, start_utc DESC LIMIT 1""", (TEAM, TEAM))
    return {"latest": latest, "leaders": leaders, "recent": recent, "upcoming": upcoming,
            "reddit": reddit.get_posts()}

@app.get("/games/{game_id}")
def game(game_id: str):
    g = rows("SELECT * FROM games WHERE game_id=?", (game_id,))
    box = rows("SELECT * FROM player_games WHERE game_id=? ORDER BY pts DESC", (game_id,))
    return {"game": g[0] if g else None, "box": box}

@app.get("/games/{game_id}/plays")
def plays(game_id: str, after: int = 0):
    return rows("""SELECT * FROM plays WHERE game_id=? AND action_number>? ORDER BY action_number""",
                (game_id, after))

@app.get("/games/{game_id}/stream")
async def stream(game_id: str):
    q = poller.hub.subscribe()
    async def gen():
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"; continue
                if ev["game_id"] == game_id:
                    yield f"data: {json.dumps(ev)}\n\n"
        finally:
            poller.hub.unsubscribe(q)
    return StreamingResponse(gen(), media_type="text/event-stream")

@app.get("/shots")
def shots(player_id: int | None = None, lineup: str | None = None,
          game_id: str | None = None, team: str | None = None,
          period: int | None = None):
    """lineup = five person_ids joined by '-' (any order)."""
    where, args = [], []
    if player_id: where.append("person_id=?"); args.append(player_id)
    if lineup:
        key = "-".join(sorted(lineup.split("-"), key=int)); where.append("lineup=?"); args.append(key)
    if game_id: where.append("game_id=?"); args.append(game_id)
    if team: where.append("team=?"); args.append(team)
    if period: where.append("period=?"); args.append(period)
    sql = "SELECT x,y,made,is_three,player,person_id,assist_id,opp_lineup,period,clock,game_id,lineup FROM shots"
    if where: sql += " WHERE " + " AND ".join(where)
    return rows(sql, args)


@app.get("/roster")
def roster():
    """Celtics players with season averages (from stored box scores)."""
    return rows("""SELECT p.person_id AS id, p.name, p.jersey, p.position, p.jersey AS number, p.position AS pos,
        COUNT(g.game_id) AS gp, ROUND(AVG(g.pts),1) AS pts,
        ROUND(AVG(g.reb),1) AS reb, ROUND(AVG(g.ast),1) AS ast
        FROM players p LEFT JOIN player_games g ON g.person_id=p.person_id
        WHERE p.team=? GROUP BY p.person_id ORDER BY pts DESC""", (TEAM,))

@app.get("/players/{person_id}")
def player(person_id: int):
    info = rows("SELECT person_id AS id, name, jersey, position, team FROM players WHERE person_id=?", (person_id,))
    avg = rows("""SELECT COUNT(*) AS gp, ROUND(AVG(pts),1) AS pts, ROUND(AVG(reb),1) AS reb,
        ROUND(AVG(ast),1) AS ast FROM player_games WHERE person_id=?""", (person_id,))
    sh = rows("""SELECT COUNT(*) AS fga, COALESCE(SUM(made),0) AS fgm, COALESCE(SUM(is_three),0) AS fg3a,
        COALESCE(SUM(CASE WHEN is_three=1 THEN made ELSE 0 END),0) AS fg3m
        FROM shots WHERE person_id=?""", (person_id,))
    return {"player": info[0] if info else None, "averages": avg[0], "shots": sh[0]}

@app.get("/lineups")
def lineups(limit: int = 20, min_fga: int = 10):
    """Most-used Celtics lineups (by shots taken), with player names for the shot chart picker."""
    names = {r["id"]: r["name"] for r in rows("SELECT person_id AS id, name FROM players")}
    out = []
    for r in rows("""SELECT lineup, COUNT(*) AS fga FROM shots WHERE team=? AND lineup!=''
        GROUP BY lineup HAVING COUNT(*)>=? ORDER BY fga DESC LIMIT ?""", (TEAM, min_fga, limit)):
        ids = [int(i) for i in r["lineup"].split("-") if i]
        label = " / ".join(names.get(i, str(i)).split(" ")[-1] for i in ids)
        out.append({"id": r["lineup"], "ids": ids, "name": label, "fga": r["fga"]})
    return out


@app.get("/games/{game_id}/boxscore")
def boxscore(game_id: str):
    """Quarter scores, team comparison and Celtics player lines for the box score drawer."""
    box = build_boxscore(game_id)
    if box is None:
        raise HTTPException(status_code=404, detail="game not found")
    return box


@app.get("/games")
def games():
    """Completed Celtics games with opponent, coach, result, margin and days of rest."""
    return games_meta()

@app.get("/opponents")
def opponents():
    """Opposing players seen in stored box scores (for the opponent-player filter)."""
    return rows("SELECT person_id AS id, name, team FROM players WHERE team IS NOT NULL AND team!=? ORDER BY team, name", (TEAM,))

@app.get("/stats/games")
def stats_games():
    """One row per Celtics player per completed game; the Stats tab aggregates these over the selected games."""
    return rows("""SELECT g.game_id, g.person_id, g.player, g.minutes, g.pts, g.reb, g.ast, g.stl, g.blk, g.tov,
        g.fgm, g.fga, g.fg3m, g.fg3a, g.ftm, g.fta, g.pm
        FROM player_games g JOIN games ga ON ga.game_id=g.game_id
        WHERE g.team=? AND ga.status=3 ORDER BY ga.start_utc""", (TEAM,))


from pathlib import Path
from fastapi.responses import HTMLResponse

@app.get("/health")
def health():
    return {"status": "ok", "team": TEAM}

@app.get("/", response_class=HTMLResponse)
def index():
    ui_path = Path(__file__).resolve().parent.parent / "index.html"
    if ui_path.exists():
        return ui_path.read_text(encoding="utf-8")
    return "<h1>Celtics Hub API Running</h1><p>Visit <a href='/docs'>/docs</a> for endpoints.</p>"
