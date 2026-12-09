# Celtics Hub backend

FastAPI service: polls live NBA feeds, stores plays/shots/box scores in SQLite,
streams live events (SSE), and serves Reddit posts.

## Run
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    export REDDIT_UA="celtics-hub/0.1 (by u/yourname)"
    uvicorn app.main:app --host 0.0.0.0 --port 8000

## Endpoints
- GET /home                     leaders, recent 5, next 5, Reddit posts
- GET /games/{id}               game row + box score
- GET /games/{id}/plays?after=N play-by-play catch-up
- GET /games/{id}/stream        SSE: {"type":"play"|"score", ...}
- GET /shots?player_id=&lineup=&game_id=&team=&period=   shot-chart data

## Notes
- All NBA calls are in app/nba_client.py (swap providers there).
- Run from a home/residential connection; cloud IPs are often blocked.
- Lineup keys are person_ids sorted and joined with "-".
- Unverified against live feeds: field names in nba_client.season_schedule()
  and some pbp fields (xLegacy/yLegacy, isFieldGoal). Test on a game night.
- Check Reddit's API terms before going public; consider OAuth.

- Shots now store assist_id (assistPersonId from play-by-play) for the assist-network view. Existing DBs get the column automatically on startup; shots saved before this change will have no assist data, so delete celtics.db to re-collect.

## Roster endpoints
- GET /roster            Celtics players + season averages (roster refreshed daily; also learned from box scores)
- GET /players/{id}      one player: info, averages, shooting totals
- GET /lineups           most-used lineups for the shot chart picker
(The roster call uses stats.nba.com; check CommonTeamRoster column names on first run.)

## Homepage feed
GET /home returns: latest (live game if one is on, else the most recent final, with quarter scores),
leaders (top 3 each for PTS/REB/AST), recent 5, upcoming 5, and Reddit posts.
A backfill job processes completed games in the background (3 per 2 minutes) so leaders and shot charts
fill in without waiting for live games. Delete celtics.db if you ran an earlier version.

## Box score
GET /games/{id}/boxscore returns quarters, team comparison bars, and Celtics player lines (min, pts, reb, ast,
stl, blk, FG, 3PT, +/-). "available": false means the game has not been processed yet (backfill picks it up).
/roster now also returns `number` and `pos` (aliases of jersey/position). DNPs are no longer stored, so season
averages only count games a player played in. Delete celtics.db to re-collect box scores with the new columns.

## Game selection + stats endpoints
- GET /games         completed games: opponent, coach, result, margin, days of rest
- GET /opponents     opposing players (opponent-player filter)
- GET /stats/games   per-player per-game lines (Stats tab aggregates these over the selected games)
- /shots now includes opp_lineup (the five defenders on each shot). Head coaches are looked up in the
  background (coach_loop). Delete celtics.db to re-collect with the new columns.
