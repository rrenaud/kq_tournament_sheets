"""Cache every HiveMind game newer than a given id, by reading the game list's pages (read once, rate limited).

HiveMind's game list (/api/game/game/) ignores filters: it pages through all games,
20 per page, oldest id first. Older pages never change, so a full page is cached
for good (cache/hivemind/games_page/<page>.json); the last, partial page is fetched
again on the next run. The first page to read is found by binary search on page
number, using cached pages where possible.

    python scripts/fetch_recent_games.py --after-id 1718882 --max-pages 3   # smoke test
    python scripts/fetch_recent_games.py --after-id 1718882
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kqcache  # noqa: E402

API = "https://kqhivemind.com/api/game/game/"
PAGE = 20


def page_path(n: int) -> Path:
    return kqcache.CACHE / "hivemind" / "games_page" / f"{n}.json"


def get_page(n: int, force: bool = False) -> dict | None:
    """{count, results} for page n; a cached partial page is refetched."""
    path = page_path(n)
    if path.exists() and not force:
        cached = json.loads(path.read_text())
        if isinstance(cached, dict) and len(cached.get("results", [])) < PAGE:
            force = True  # the last page was still filling when cached
    return kqcache.get(path, f"{API}?page={n}",
                       lambda: {k: v for k, v in json.loads(kqcache.read_url(f"{API}?page={n}")).items()
                                if k in ("count", "results")}, force)


def first_page_after(game_id: int, total: int) -> int:
    lo, hi = 1, (total + PAGE - 1) // PAGE
    while lo < hi:  # smallest page whose last id is > game_id
        mid = (lo + hi) // 2
        page = get_page(mid)
        last = int(page["results"][-1]["id"]) if page and page.get("results") else 0
        if last > game_id:
            hi = mid
        else:
            lo = mid + 1
    return lo


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--after-id", type=int, required=True, help="the export's highest game id")
    ap.add_argument("--max-pages", type=int)
    args = ap.parse_args()
    first = get_page(1)
    total = int(first["count"])
    start = first_page_after(args.after_id, total)
    end = (total + PAGE - 1) // PAGE
    if args.max_pages:
        end = min(end, start + args.max_pages - 1)
    print(f"{total} games on HiveMind; reading pages {start}-{end} (ids after {args.after_id})", flush=True)
    t0, n = time.time(), 0
    for i, p in enumerate(range(start, end + 1), 1):
        page = get_page(p)
        n += sum(int(g["id"]) > args.after_id for g in (page or {}).get("results", []))
        if i % 200 == 0 or p == end:
            print(f"  page {p}/{end}: {n} new games, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
