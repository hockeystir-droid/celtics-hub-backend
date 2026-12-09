"""Track who is on the floor by replaying substitutions."""
from collections import defaultdict

class FloorTracker:
    def __init__(self):
        self.on = defaultdict(set)  # team_id -> set(person_id)
        self.teams = []

    def seed_starters(self, box: dict):
        for side in ("homeTeam", "awayTeam"):
            t = box[side]
            self.teams.append(t["teamId"])
            for p in t["players"]:
                if p.get("starter") == "1":
                    self.on[t["teamId"]].add(p["personId"])

    def apply(self, a: dict):
        if a.get("actionType") != "substitution":
            return
        team, pid = a.get("teamId"), a.get("personId")
        if a.get("subType") == "out":
            self.on[team].discard(pid)
        elif a.get("subType") == "in":
            self.on[team].add(pid)

    def key(self, team_id) -> str:
        return "-".join(str(i) for i in sorted(self.on[team_id]))

    def opp_key(self, team_id) -> str:
        """Lineup key of the team that is NOT team_id (the defenders on a shot)."""
        other = [t for t in self.teams if t != team_id]
        return self.key(other[0]) if other else ""
