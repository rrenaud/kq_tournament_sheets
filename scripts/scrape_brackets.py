"""Cache every HiveMind tournament's matches and the Challonge brackets they link to.

1. Seeds cache/hivemind/ from kq_stream_highlights/cache/hivemind (same layout),
   so anything that project already fetched is not fetched again.
2. For each HiveMind tournament up to today, caches its matches from the HiveMind
   API (cache/hivemind/matches_by_tournament/<id>.json).
3. For each bracket linked to Challonge, caches the bracket's /module page state
   (cache/challonge/module/<org>/<bracket>.json).
4. Writes challonge/matches.csv: every Challonge match with its HiveMind
   tournament and bracket ids.

A cached file counts as final once it was fetched at least FINAL_AFTER days after
the tournament's date; an earlier fetch (taken while the event might still have
been running) is refreshed once. Nothing final is ever fetched again.

    python scripts/scrape_brackets.py --limit 5     # smoke test
    python scripts/scrape_brackets.py               # everything, ~1 request / 3 s to Challonge
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import challonge_fetch as cf  # noqa: E402
import kqcache  # noqa: E402

HM = "https://kqhivemind.com/api/tournament"
SEED = Path.home() / "projects/kq_stream_highlights/cache/hivemind"
SEED_FETCHED = "2026-03-03T09:23:10+00:00"  # last commit of that cache
FINAL_AFTER = timedelta(days=7)


def hm_matches(tid: int, force: bool) -> list | None:
    def fetch():
        out, page = [], 1
        while True:
            url = f"{HM}/match/?tournament_id={tid}&page={page}&limit=100"
            data = json.loads(kqcache.read_url(url))
            out += data.get("results", [])
            if not data.get("next"):
                return out
            page += 1
    path = kqcache.CACHE / "hivemind" / "matches_by_tournament" / f"{tid}.json"
    return kqcache.get(path, f"{HM}/match/?tournament_id={tid}", fetch, force)


def needs_refresh(path: Path, event_date: datetime) -> bool:
    """True if `path` is cached but was fetched too soon after the event to be final."""
    if not path.exists():
        return False
    at = kqcache.fetched_at(path)
    return at is None or at < event_date + FINAL_AFTER


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="only the first N tournaments (smoke test)")
    args = ap.parse_args()

    seeded = kqcache.seed_from(SEED, kqcache.CACHE / "hivemind", SEED_FETCHED) if SEED.exists() else 0
    print(f"seeded {seeded} files from {SEED}", flush=True)

    tours = {int(t["id"]): t for f in glob.glob(str(kqcache.ROOT / "hivemind/raw/raw_tournaments_*.json"))
             for t in json.load(open(f))["results"]}
    now = datetime.now(timezone.utc)
    todo = []
    for tid, t in sorted(tours.items()):
        try:
            day = datetime.fromisoformat(t["date"]).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if datetime(2015, 1, 1, tzinfo=timezone.utc) < day < now:
            todo.append((tid, t, day))
    todo = todo[: args.limit] if args.limit else todo
    print(f"{len(todo)} tournaments", flush=True)

    rows, n_hm_net, n_ch_net, t0 = [], 0, 0, time.time()
    for i, (tid, t, day) in enumerate(todo, 1):
        path = kqcache.CACHE / "hivemind" / "matches_by_tournament" / f"{tid}.json"
        refresh = needs_refresh(path, day) and now > day + FINAL_AFTER
        n_hm_net += refresh or not path.exists()
        ms = hm_matches(tid, force=refresh) or []
        brackets = {}
        for m in ms:
            b = m.get("bracket_info") or {}
            if b.get("linked_bracket_id"):
                brackets[b["id"]] = (str(b["linked_bracket_id"]), b.get("linked_org") or None, b.get("name"))
        for hm_bracket, (cid, org, bname) in brackets.items():
            url = cf.bracket_url(cid, org)
            cpath = cf.cache_path(url)
            refresh = needs_refresh(cpath, day) and now > day + FINAL_AFTER
            n_ch_net += refresh or not cpath.exists()
            state = cf.get_state(url, force=refresh)
            if state is None:
                continue
            for r in cf.matches(cid, state):
                rows.append({"hm_tournament_id": tid, "hm_tournament": t["name"], "date": t["date"],
                             "hm_bracket_id": hm_bracket, "hm_bracket": bname, "challonge_url": url, **r})
        if i % 25 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)} tournaments, {len(rows)} challonge matches, network reads: "
                  f"{n_hm_net} hivemind, {n_ch_net} challonge, {time.time() - t0:.0f}s", flush=True)

    out = kqcache.ROOT / "challonge" / "matches.csv"
    out.parent.mkdir(exist_ok=True)
    if rows:
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    print(f"wrote {out}: {len(rows)} matches", flush=True)


if __name__ == "__main__":
    main()
