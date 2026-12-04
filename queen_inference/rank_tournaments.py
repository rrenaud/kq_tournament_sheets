"""Rank tournaments by how much video-based queen inference would add.

For each tournament with HiveMind-listed YouTube video: its bracket teams that appear in
games a video covers, those whose queen HiveMind does not know (no queen-position sign-in by
a team member in any game), and the team-games on video of those unknown-queen teams (the
score).

Games of elimination-stage matches missing from cache/hivemind/games_by_match/ are fetched
(0.5 s per match); other matches' games, including the ~10k older matches with no stage
(Challonge-linked, which HiveMind has no games for), are read from the cache only, unless --fetch-all, which asks
HiveMind about every match of all ~260 video tournaments (thousands of requests, an hour+).
Pool games only add queen sign-ins, so skipping uncached ones can only overcount unknown queens.

    python queen_inference/rank_tournaments.py [--top 40] [--no-fetch | --fetch-all]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import timedelta

from build_manifest import BRACKET_STAGES, HM, QUEEN_POSITIONS, VIDEOS, games_for_match, load, ts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--no-fetch", action="store_true", help="cache only, no network")
    ap.add_argument("--fetch-all", action="store_true", help="also fetch non-bracket matches")
    args = ap.parse_args()

    def games(match_id: int, stage: str | None) -> list:
        if (stage in ("double_elim", "single_elim") or args.fetch_all) and not args.no_fetch:
            return games_for_match(match_id) or []
        f = HM / "games_by_match" / f"{match_id}.json"
        return load(f) if f.exists() else []

    videos = defaultdict(list)
    for line in VIDEOS.open():
        v = json.loads(line)
        if v["service"] == "youtube" and v["tournament_id"]:
            s = ts(v["start_time"])
            videos[v["cabinet_id"]].append((s, s + timedelta(seconds=v["length_seconds"]), v["tournament_id"]))
    rows = []
    for tid in sorted({t for vs in videos.values() for *_, t in vs}):
        mf = HM / "matches_by_tournament" / f"{tid}.json"
        if not mf.exists():
            continue
        pf = HM / "players_by_tournament" / f"{tid}.json"
        user_team = {p["user"]: p["team"] for p in load(pf) if p.get("user")} if pf.exists() else {}
        known, team_games, name = set(), Counter(), ""
        for m in load(mf):
            name = (m.get("tournament") or {}).get("name", name)
            stage = (m.get("bracket_info") or {}).get("stage_type")
            bracket = stage in BRACKET_STAGES
            for g in games(m["id"], stage):
                known |= {user_team[u["user"]] for u in g["users"]
                          if u["player_id"] in QUEEN_POSITIONS and u["user"] in user_team}
                start = ts(g["start_time"])
                if bracket and any(a <= start <= b for a, b, _ in videos.get(g["cabinet"]["id"], [])):
                    team_games[m["blue_team"]] += 1
                    team_games[m["gold_team"]] += 1
        if team_games:
            unknown = [t for t in team_games if t not in known]
            rows.append((sum(team_games[t] for t in unknown), tid, name, len(team_games), len(unknown),
                         sum(team_games.values())))
    rows.sort(reverse=True)
    print(f"{'score':>5} {'tid':>4}  {'tournament':40} teams unknownQ teamGamesOnVideo")
    for score, tid, name, n, unk, tg in rows[: args.top]:
        print(f"{score:5} {tid:4}  {name[:40]:40} {n:5} {unk:8} {tg:6}")


if __name__ == "__main__":
    main()
