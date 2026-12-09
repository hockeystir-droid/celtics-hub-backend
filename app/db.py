import sqlite3
from contextlib import contextmanager
from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS games(
  game_id TEXT PRIMARY KEY, start_utc TEXT, status INTEGER,
  home TEXT, away TEXT, home_score INTEGER, away_score INTEGER, finalized INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS plays(
  game_id TEXT, action_number INTEGER, period INTEGER, clock TEXT, team TEXT,
  person_id INTEGER, player TEXT, action_type TEXT, sub_type TEXT, description TEXT,
  score_home INTEGER, score_away INTEGER, lineup TEXT,
  PRIMARY KEY(game_id, action_number));
CREATE TABLE IF NOT EXISTS shots(
  game_id TEXT, action_number INTEGER, period INTEGER, clock TEXT, team TEXT,
  person_id INTEGER, player TEXT, x REAL, y REAL, made INTEGER, is_three INTEGER,
  lineup TEXT, PRIMARY KEY(game_id, action_number));
CREATE TABLE IF NOT EXISTS player_games(
  game_id TEXT, person_id INTEGER, player TEXT, team TEXT,
  minutes TEXT, pts INTEGER, reb INTEGER, ast INTEGER,
  PRIMARY KEY(game_id, person_id));
CREATE TABLE IF NOT EXISTS players(
  person_id INTEGER PRIMARY KEY, name TEXT, jersey TEXT, position TEXT, team TEXT);
CREATE TABLE IF NOT EXISTS coaches(team TEXT PRIMARY KEY, name TEXT);
CREATE INDEX IF NOT EXISTS idx_shots_player ON shots(person_id);
CREATE INDEX IF NOT EXISTS idx_shots_lineup ON shots(lineup);
"""

@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()

def init_db():
    with conn() as c:
        c.executescript(SCHEMA)
        for ddl in ("ALTER TABLE shots ADD COLUMN assist_id INTEGER",
                    "ALTER TABLE games ADD COLUMN period INTEGER",
                    "ALTER TABLE games ADD COLUMN clock TEXT",
                    "ALTER TABLE games ADD COLUMN periods TEXT",
                    "ALTER TABLE player_games ADD COLUMN stl INTEGER",
                    "ALTER TABLE player_games ADD COLUMN blk INTEGER",
                    "ALTER TABLE player_games ADD COLUMN fgm INTEGER",
                    "ALTER TABLE player_games ADD COLUMN fga INTEGER",
                    "ALTER TABLE player_games ADD COLUMN fg3m INTEGER",
                    "ALTER TABLE player_games ADD COLUMN fg3a INTEGER",
                    "ALTER TABLE player_games ADD COLUMN tov INTEGER",
                    "ALTER TABLE player_games ADD COLUMN pm INTEGER",
                    "ALTER TABLE player_games ADD COLUMN ftm INTEGER",
                    "ALTER TABLE player_games ADD COLUMN fta INTEGER",
                    "ALTER TABLE shots ADD COLUMN opp_lineup TEXT"):
            try:
                c.execute(ddl)
            except sqlite3.OperationalError:
                pass  # column already exists
