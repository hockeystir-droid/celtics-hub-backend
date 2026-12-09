import asyncio, json
from . import nba_client as nba
from .config import TEAM, TEAM_ID, LIVE_POLL_SECONDS, IDLE_POLL_SECONDS, SCHEDULE_REFRESH_SECONDS
from .db import conn
from .lineups import FloorTracker

class Hub:
    """Fan-out of live events to SSE subscribers."""
    def __init__(self):
        self.subs: set[asyncio.Queue] = set()
    def subscribe(self):
        q = asyncio.Queue(maxsize=200); self.subs.add(q); return q
    def unsubscribe(self, q): self.subs.discard(q)
    def publish(self, event: dict):
        for q in list(self.subs):
            try: q.put_nowait(event)
            except asyncio.QueueFull: pass

hub = Hub()
_last_action: dict[str, int] = {}
_floor: dict[str, FloorTracker] = {}

def _save_game(g: dict, finalized=False):
    periods = json.dumps({"home": [x.get("score") for x in g["homeTeam"].get("periods", [])],
                          "away": [x.get("score") for x in g["awayTeam"].get("periods", [])]})
    with conn() as c:
        c.execute("""INSERT INTO games(game_id,start_utc,status,home,away,home_score,away_score,finalized,period,clock,periods)
          VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(game_id) DO UPDATE SET
          status=excluded.status, home_score=excluded.home_score, away_score=excluded.away_score,
          finalized=MAX(finalized, excluded.finalized), period=excluded.period,
          clock=excluded.clock, periods=excluded.periods""",
          (g["gameId"], g.get("gameTimeUTC"), g["gameStatus"], g["homeTeam"]["teamTricode"],
           g["awayTeam"]["teamTricode"], g["homeTeam"]["score"], g["awayTeam"]["score"],
           int(finalized), g.get("period"), g.get("gameClock"), periods))

def _process_actions(game_id: str, actions: list[dict]):
    floor = _floor.get(game_id)
    if floor is None:
        floor = _floor[game_id] = FloorTracker()
        floor.seed_starters(nba.box_score(game_id))
    seen = _last_action.get(game_id, 0)
    new = []
    with conn() as c:
        for a in sorted(actions, key=lambda a: a["actionNumber"]):
            floor.apply(a)  # replay every action so floor state stays correct
            if a["actionNumber"] <= seen:
                continue
            lineup = floor.key(a.get("teamId"))
            c.execute("INSERT OR IGNORE INTO plays VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (game_id, a["actionNumber"], a.get("period"), a.get("clock"), a.get("teamTricode"),
               a.get("personId"), a.get("playerNameI"), a.get("actionType"), a.get("subType"),
               a.get("description"), a.get("scoreHome"), a.get("scoreAway"), lineup))
            if a.get("isFieldGoal") and a.get("xLegacy") is not None:
                c.execute("INSERT OR IGNORE INTO shots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (game_id, a["actionNumber"], a.get("period"), a.get("clock"), a.get("teamTricode"),
                   a.get("personId"), a.get("playerNameI"), a["xLegacy"], a["yLegacy"],
                   int(a.get("shotResult") == "Made"), int(a.get("actionType") == "3pt"), lineup,
                   a.get("assistPersonId") or None,
                   floor.opp_key(a.get("teamId"))))
            new.append(a)
            _last_action[game_id] = a["actionNumber"]
    for a in new:
        hub.publish({"type": "play", "game_id": game_id, "play": {
            k: a.get(k) for k in ("actionNumber", "period", "clock", "teamTricode",
            "playerNameI", "description", "scoreHome", "scoreAway", "actionType")}})

def _save_box(game_id: str):
    box = nba.box_score(game_id)
    with conn() as c:
        for side in ("homeTeam", "awayTeam"):
            t = box[side]
            for p in t["players"]:
                s = p["statistics"]
                if s.get("minutes") and not str(s["minutes"]).startswith("PT00M00"):  # skip DNPs
                    c.execute("""INSERT OR REPLACE INTO player_games
                      (game_id,person_id,player,team,minutes,pts,reb,ast,stl,blk,fgm,fga,fg3m,fg3a,tov,pm,ftm,fta)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (game_id, p["personId"], p["name"], t["teamTricode"], s.get("minutes"),
                       s.get("points"), s.get("reboundsTotal"), s.get("assists"),
                       s.get("steals"), s.get("blocks"), s.get("fieldGoalsMade"), s.get("fieldGoalsAttempted"),
                       s.get("threePointersMade"), s.get("threePointersAttempted"),
                       s.get("turnovers"), s.get("plusMinusPoints"),
                       s.get("freeThrowsMade"), s.get("freeThrowsAttempted")))
                c.execute("""INSERT INTO players(person_id,name,jersey,position,team) VALUES(?,?,?,?,?)
                  ON CONFLICT(person_id) DO UPDATE SET name=excluded.name, team=excluded.team,
                  jersey=COALESCE(excluded.jersey, jersey), position=COALESCE(excluded.position, position)""",
                  (p["personId"], p["name"], p.get("jerseyNum") or None, p.get("position") or None, t["teamTricode"]))

def _tick() -> bool:
    """One poll cycle. Returns True if a Celtics game is live."""
    games = [g for g in nba.today_games()
             if TEAM in (g["homeTeam"]["teamTricode"], g["awayTeam"]["teamTricode"])]
    live = False
    for g in games:
        status = g["gameStatus"]  # 1 scheduled, 2 live, 3 final
        if status == 1:
            _save_game(g); continue
        with conn() as c:
            done = c.execute("SELECT finalized FROM games WHERE game_id=?", (g["gameId"],)).fetchone()
        if done and done["finalized"]:
            continue
        _process_actions(g["gameId"], nba.play_by_play(g["gameId"]))
        _save_game(g, finalized=(status == 3))
        hub.publish({"type": "score", "game_id": g["gameId"], "status": status,
                     "period": g.get("period"), "clock": g.get("gameClock"),
                     "home": g["homeTeam"]["score"], "away": g["awayTeam"]["score"]})
        if status == 3:
            _save_box(g["gameId"])
        else:
            live = True
    return live

async def live_loop():
    while True:
        live = False
        try:
            live = await asyncio.to_thread(_tick)
        except Exception as e:  # never let the loop die
            print("poll error:", repr(e))
        await asyncio.sleep(LIVE_POLL_SECONDS if live else IDLE_POLL_SECONDS)

def _refresh_schedule():
    with conn() as c:
        for g in nba.season_schedule():
            h, a = g["homeTeam"], g["awayTeam"]
            if TEAM not in (h.get("teamTricode"), a.get("teamTricode")):
                continue
            c.execute("""INSERT INTO games(game_id,start_utc,status,home,away,home_score,away_score)
              VALUES(?,?,?,?,?,?,?) ON CONFLICT(game_id) DO UPDATE SET
              start_utc=excluded.start_utc, status=excluded.status""",
              (g["gameId"], g.get("gameDateTimeUTC"), g.get("gameStatus"),
               h.get("teamTricode"), a.get("teamTricode"), h.get("score"), a.get("score")))

async def schedule_loop():
    while True:
        try:
            await asyncio.to_thread(_refresh_schedule)
        except Exception as e:
            print("schedule error:", repr(e))
        await asyncio.sleep(SCHEDULE_REFRESH_SECONDS)


def _refresh_roster():
    with conn() as c:
        for r in nba.team_roster(TEAM_ID):
            c.execute("""INSERT INTO players(person_id,name,jersey,position,team) VALUES(?,?,?,?,?)
              ON CONFLICT(person_id) DO UPDATE SET name=excluded.name, team=excluded.team,
              jersey=excluded.jersey, position=excluded.position""",
              (r["PLAYER_ID"], r["PLAYER"], str(r.get("NUM") or "") or None, r.get("POSITION") or None, TEAM))

async def roster_loop():
    while True:
        try:
            await asyncio.to_thread(_refresh_roster)
        except Exception as e:
            print("roster error:", repr(e))
        await asyncio.sleep(24 * 3600)


_bf_failed: set[str] = set()

def _backfill(limit: int = 3):
    """Load play-by-play + box scores for completed Celtics games we have not processed yet,
    so leaders and shot charts fill in without waiting for live games. Verify on first run."""
    with conn() as c:
        ids = [r["game_id"] for r in c.execute(
            """SELECT game_id FROM games WHERE status=3 AND finalized=0 AND (home=? OR away=?)
               ORDER BY start_utc DESC LIMIT 30""", (TEAM, TEAM)) if r["game_id"] not in _bf_failed][:limit]
    for gid in ids:
        try:
            _process_actions(gid, nba.play_by_play(gid))
            _save_box(gid)
            with conn() as c:
                c.execute("UPDATE games SET finalized=1 WHERE game_id=?", (gid,))
        except Exception as e:
            _bf_failed.add(gid)
            print("backfill error", gid, repr(e))

async def backfill_loop():
    await asyncio.sleep(20)  # let the schedule load first
    while True:
        await asyncio.to_thread(_backfill)
        await asyncio.sleep(120)


def _refresh_coaches(limit: int = 4) -> int:
    """Look up head coaches for opponents we do not have yet. Returns how many are still missing."""
    with conn() as c:
        opps = {r[0] for r in c.execute("SELECT away FROM games WHERE home=? UNION SELECT home FROM games WHERE away=?", (TEAM, TEAM))}
        have = {r[0] for r in c.execute("SELECT team FROM coaches")}
    missing = sorted(opps - have)
    for t in missing[:limit]:
        try:
            name = nba.head_coach(t)
            if name:
                with conn() as c:
                    c.execute("INSERT OR REPLACE INTO coaches(team,name) VALUES(?,?)", (t, name))
        except Exception as e:
            print("coach error", t, repr(e))
    return max(0, len(missing) - limit)

async def coach_loop():
    await asyncio.sleep(60)
    while True:
        left = await asyncio.to_thread(_refresh_coaches)
        await asyncio.sleep(300 if left else 24 * 3600)
