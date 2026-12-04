"""Build the queen-inference manifest: every bracket game of the chosen tournaments that a
HiveMind-listed YouTube video covers, with its offset into the video, both teams' rosters,
and the queens HiveMind already knows from cabinet sign-ins (the ground truth to score against).

Needs this repo's HiveMind cache and kq_stream_highlights' video cache
(~/kq_stream_highlights/cache/tournament_videos/all_videos.jsonl). Missing match games are
fetched into cache/hivemind/games_by_match/ via scripts/fetch_match_games.py.

    python queen_inference/build_manifest.py                      # the trial set
    python queen_inference/build_manifest.py --tournaments 849 889 --out m.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_match_games import games_for_match  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aliases  # noqa: E402

VIDEOS = Path.home() / "kq_stream_highlights/cache/tournament_videos/all_videos.jsonl"
HM = ROOT / "cache" / "hivemind"
BRACKET_STAGES = {"double_elim", "single_elim", None}  # None: older/challonge-linked brackets
QUEEN_POSITIONS = {1: "gold", 2: "blue"}  # HiveMind player_id of the two queens

# Trial: tournaments with the most unknown-queen bracket games on video, plus Spring
# Queening 2026 Saturday whose 12 known queens make it the accuracy check.
TRIAL_TOURNAMENTS = [849, 889, 654, 820]
# Draft tournaments register only captains on HiveMind; their players come from the
# companion bracket event, whose roster is the candidate pool for teams with < 4 players.
POOLS = {889: [849], 654: [575]}
ROSTER_COMPLETE = 4
TRIAL_VIDEOS = [  # 10 videos covering their bracket games
    "NFWoM2srwqk", "JNs4Q1mPHpU", "cedqS6e8yN0", "kdWN_XkPcNI",  # 849 Spring Queening 2026
    "L1eVF_Hk7mA", "AVnmataj3HI",                                # 889 SQ 2026 Sunday Draft
    "NRPAxJj0STM", "b9Xy_2YAjSM",                                # 654 SQ 2025 Sunday Draft
    "qCh_f6vOY_o", "v_vtE7IIqjc",                                # 820 FPKQL Seattle Feb 2026
]


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def yt_id(v: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|^)([A-Za-z0-9_-]{11})(?:$|[&?#])", v.strip())
    return m.group(1) if m else v.strip()


def load(p: Path) -> list:
    d = json.loads(p.read_text())
    return d if isinstance(d, list) else d.get("results", [])


def pool(tid: int, exclude: set[str]) -> list[dict]:
    """Players (with aliases) of the companion events of a draft tournament."""
    out = {}
    for pt in POOLS.get(tid, []):
        players = load(HM / "players_by_tournament" / f"{pt}.json")
        teams = {t["id"]: t["name"] for t in load(HM / "teams_by_tournament" / f"{pt}.json")}
        roster = defaultdict(list)
        for p in players:
            roster[p.get("team")].append({"player_id": p["id"], "name": p["name"].strip()})
        aliases.attach(pt, roster, teams, {p["id"]: p.get("user") for p in players})
        for p in (p for r in roster.values() for p in r):
            if p["name"] not in exclude:
                out.setdefault(p["name"], {"name": p["name"], "aliases": p["aliases"]})
    return sorted(out.values(), key=lambda p: p["name"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tournaments", type=int, nargs="+", default=TRIAL_TOURNAMENTS)
    ap.add_argument("--videos", nargs="*", default=TRIAL_VIDEOS, help="restrict to these video ids (empty: all)")
    ap.add_argument("--out", default=str(Path(__file__).with_name("trial_manifest.json")))
    args = ap.parse_args()
    keep = set(args.videos or [])

    videos = defaultdict(list)  # cabinet id -> videos
    for line in VIDEOS.open():
        v = json.loads(line)
        v["video_id"] = yt_id(v["video_id"])
        v["start"] = ts(v["start_time"])
        v["end"] = v["start"] + timedelta(seconds=v["length_seconds"])
        if v["service"] == "youtube" and (not keep or v["video_id"] in keep):
            videos[v["cabinet_id"]].append(v)

    out_videos: dict[str, dict] = {}
    tournaments = {}
    for tid in args.tournaments:
        players = load(HM / "players_by_tournament" / f"{tid}.json")
        teams = {t["id"]: t["name"] for t in load(HM / "teams_by_tournament" / f"{tid}.json")}
        roster = defaultdict(list)
        user_to_player = {}
        for p in players:
            if p.get("team") is None:  # registered but never put on a team
                continue
            roster[p["team"]].append({"player_id": p["id"], "name": p["name"].strip()})
            if p.get("user"):
                user_to_player[p["user"]] = p
        sheet_queens = aliases.attach(tid, roster, teams, {p["id"]: p.get("user") for p in players})
        queen_counts = defaultdict(Counter)  # team -> player name -> games signed in as queen
        matches = load(HM / "matches_by_tournament" / f"{tid}.json")
        tname = matches[0]["tournament"]["name"] if matches else str(tid)
        n_games = 0
        for m in matches:
            games = games_for_match(m["id"]) or []
            for g in games:
                for u in g["users"]:
                    p = user_to_player.get(u["user"])
                    if u["player_id"] in QUEEN_POSITIONS and p:
                        queen_counts[p["team"]][p["name"].strip()] += 1
            if (m.get("bracket_info") or {}).get("stage_type") not in BRACKET_STAGES:
                continue
            for g in games:
                start, end = ts(g["start_time"]), ts(g["end_time"]) if g.get("end_time") else None
                for v in videos.get(g["cabinet"]["id"], []):
                    if not v["start"] <= start <= v["end"]:
                        continue
                    ov = out_videos.setdefault(v["video_id"], {
                        "video_id": v["video_id"], "url": f"https://www.youtube.com/watch?v={v['video_id']}",
                        "cabinet": v["cabinet_name"], "start_time": v["start_time"],
                        "length_seconds": v["length_seconds"], "games": []})
                    ov["games"].append({
                        "tournament_id": tid, "match_id": m["id"], "game_id": g["id"],
                        "stage": m.get("stage_name") or "", "round": m.get("round_name") or "",
                        "blue_team_id": m["blue_team"], "gold_team_id": m["gold_team"],
                        "offset_start": round((start - v["start"]).total_seconds(), 1),
                        "offset_end": round(((end or start) - v["start"]).total_seconds(), 1),
                        "winning_team": g.get("winning_team"), "win_condition": g.get("win_condition")})
                    n_games += 1
        tournaments[str(tid)] = {
            "name": tname, "bracket_games_on_video": n_games,
            "candidate_pool": pool(tid, {p["name"] for r in roster.values() for p in r}),
            "teams": {str(t): {"name": teams.get(t, str(t)), "players": roster[t],
                               "roster_complete": len(roster[t]) >= ROSTER_COMPLETE,
                               "known_queens": dict(queen_counts[t].most_common()),
                               "sheet_queens": sheet_queens.get(t, [])}
                      for t in sorted(set(roster) | set(teams))}}
        known = sum(1 for t in roster if queen_counts[t])
        print(f"{tid} {tname}: {n_games} bracket games on video, {known}/{len(roster)} teams with a known queen")

    for ov in out_videos.values():
        ov["games"].sort(key=lambda g: g["offset_start"])
    manifest = {"built": datetime.now().astimezone().isoformat(timespec="seconds"),
                "tournaments": tournaments,
                "videos": sorted(out_videos.values(), key=lambda v: v["video_id"])}
    Path(args.out).write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    hours = sum(v["length_seconds"] for v in out_videos.values()) / 3600
    print(f"{len(out_videos)} videos, {hours:.1f} h, "
          f"{sum(len(v['games']) for v in out_videos.values())} game windows -> {args.out}")


if __name__ == "__main__":
    main()
