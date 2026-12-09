import os

TEAM = "BOS"
TEAM_ID = 1610612738
DB_PATH = os.getenv("DB_PATH", "celtics.db")
SUBREDDIT = "bostonceltics"
# Reddit asks for a descriptive User-Agent. Put your own username in.
REDDIT_UA = os.getenv("REDDIT_UA", "celtics-hub/0.1 (by u/YOUR_USERNAME)")
HIDDEN_FLAIRS = {"meme", "shitpost", "memes"}
LIVE_POLL_SECONDS = 4      # while a Celtics game is live
IDLE_POLL_SECONDS = 60     # otherwise
REDDIT_REFRESH_SECONDS = 600
SCHEDULE_REFRESH_SECONDS = 6 * 3600
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").split(",")
