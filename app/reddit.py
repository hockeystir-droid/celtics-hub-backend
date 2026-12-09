import asyncio, time
import httpx
from .config import SUBREDDIT, REDDIT_UA, HIDDEN_FLAIRS, REDDIT_REFRESH_SECONDS

_cache: dict = {"at": 0, "posts": []}

async def refresh():
    url = f"https://www.reddit.com/r/{SUBREDDIT}/top.json?t=day&limit=50"
    async with httpx.AsyncClient(headers={"User-Agent": REDDIT_UA}, timeout=20) as c:
        r = await c.get(url); r.raise_for_status()
    posts = []
    for ch in r.json()["data"]["children"]:
        d = ch["data"]
        flair = (d.get("link_flair_text") or "").strip()
        if flair.lower() in HIDDEN_FLAIRS or d.get("over_18") or d.get("stickied"):
            continue
        posts.append({"title": d["title"], "flair": flair or "General", "score": d["score"],
                      "comments": d["num_comments"], "url": "https://reddit.com" + d["permalink"],
                      "created": d["created_utc"]})
    posts.sort(key=lambda p: p["score"], reverse=True)
    _cache.update(at=time.time(), posts=posts[:15])

def get_posts() -> list[dict]:
    return _cache["posts"]

async def reddit_loop():
    while True:
        try:
            await refresh()
        except Exception as e:
            print("reddit error:", repr(e))
        await asyncio.sleep(REDDIT_REFRESH_SECONDS)
