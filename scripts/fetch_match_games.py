"""Cache the games of every completed HiveMind tournament match after a date (read once, rate limited).

Uses HiveMind's game list filtered by tournament match, the same call and the same
cache files as kq_stream_highlights/hivemind_scraper.py:
cache/hivemind/games_by_match/<match id>.json. Each game carries its winner, win
condition, map, times, cabinet and sign-ins (users: position + user id).

    python scripts/fetch_match_games.py --after 2026-01-15 --limit 5   # smoke test
    python scripts/fetch_match_games.py --after 2026-01-15
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kqcache  # noqa: E402

GAME_API = "https://kqhivemind.com/api/game/game/"


def games_for_match(match_id: int) -> list | None:
    def fetch():
        out, page = [], 1
        while True:
            data = json.loads(kqcache.read_url(f"{GAME_API}?tournament_match_id={match_id}&page={page}&limit=100"))
            out += data.get("results", [])
            if not data.get("next"):
                return out
            page += 1
    path = kqcache.CACHE / "hivemind" / "games_by_match" / f"{match_id}.json"
    return kqcache.get(path, f"{GAME_API}?tournament_match_id={match_id}", fetch)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--after", default="2026-01-15", help="tournaments on or after this date")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()
    matches = []
    for f in sorted((kqcache.CACHE / "hivemind" / "matches_by_tournament").glob("*.json")):
        for m in json.loads(f.read_text()) or []:
            t = m.get("tournament") or {}
            if str(t.get("date") or "") >= args.after and str(m.get("is_complete")) == "True":
                matches.append(int(m["id"]))
    matches = matches[: args.limit] if args.limit else matches
    cached = sum((kqcache.CACHE / "hivemind" / "games_by_match" / f"{m}.json").exists() for m in matches)
    print(f"{len(matches)} completed matches since {args.after}; {cached} already cached", flush=True)
    t0, games = time.time(), 0
    for i, mid in enumerate(matches, 1):
        games += len(games_for_match(mid) or [])
        if i % 100 == 0 or i == len(matches):
            print(f"  {i}/{len(matches)} matches, {games} games, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
