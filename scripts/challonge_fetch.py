"""Fetch public Challonge brackets via their embeddable /module page (no API key).

The main bracket page sits behind a bot check, but /module serves the bracket
with its data in `window._initialStoreState`. Saves the raw state as
cache/challonge/module/<org>/<slug>.json (via kqcache, read once) and every match as challonge/matches.csv rows:
bracket, match id, round, team names, set score, winner.

    python scripts/challonge_fetch.py https://challonge.com/bbremixA [...]
    python scripts/challonge_fetch.py --from-sheet sheets/2023-baltimore-brawl-remix/Challonge.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kqcache  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "challonge"


def bracket_url(bracket_id: str, org: str | None = None) -> str:
    return f"https://{org}.challonge.com/{bracket_id}" if org else f"https://challonge.com/{bracket_id}"


def cache_path(bracket_url_: str) -> Path:
    """cache/challonge/module/<org or _>/<bracket id>.json"""
    u = urlparse(bracket_url_)
    org = u.hostname.split(".")[0] if u.hostname and u.hostname.count(".") >= 2 and not u.hostname.startswith("www.") else "_"
    return kqcache.CACHE / "challonge" / "module" / org / f"{u.path.strip('/').split('/')[-1]}.json"


def get_state(bracket_url_: str, force: bool = False) -> dict | None:
    """Bracket state for a Challonge URL, read from the network at most once."""
    return kqcache.get(cache_path(bracket_url_), bracket_url_ + "/module", lambda: fetch_state(bracket_url_), force)


def fetch_state(slug_url: str) -> dict:
    url = slug_url.rstrip("/") + "/module"
    html = kqcache.read_url(url, accept="text/html").decode("utf-8", "replace")
    # the page fills the state one store at a time: window._initialStoreState['Name'] = {...};
    state = {}
    for m in re.finditer(r"window\._initialStoreState\[['\"](\w+)['\"]\]\s*=\s*", html):
        state[m.group(1)], _ = json.JSONDecoder().raw_decode(html, m.end())
    if not state:
        raise ValueError(f"no bracket data in {url}")
    return state


def find_key(obj, key):
    """First value stored under `key` anywhere in a nested JSON object."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        obj = obj.values()
    if isinstance(obj, (list, type({}.values()))):
        for v in obj:
            found = find_key(v, key)
            if found is not None:
                return found
    return None


def matches(slug: str, state: dict) -> list[dict]:
    names = {}
    for p in find_key(state, "participants") or []:
        names[p["id"]] = p.get("display_name") or p.get("name")
        for gid in p.get("group_player_ids") or []:
            names[gid] = names[p["id"]]
    rows = []
    by_round = find_key(state, "matches_by_round") or {}
    for rnd, ms in by_round.items():
        for mt in ms:
            p1, p2 = (mt.get("player1") or {}), (mt.get("player2") or {})
            n1 = names.get(p1.get("id")) or p1.get("display_name")
            n2 = names.get(p2.get("id")) or p2.get("display_name")
            games = mt.get("games") or []
            s1 = sum(g[0] for g in games if len(g) == 2)
            s2 = sum(g[1] for g in games if len(g) == 2)
            win = mt.get("winner_id")
            rows.append({
                "bracket": slug, "match_id": mt["id"], "round": rnd, "identifier": mt.get("identifier"),
                "state": mt.get("state"), "team1": n1, "team2": n2, "score1": s1, "score2": s2,
                "winner": n1 if win and win == p1.get("id") else n2 if win and win == p2.get("id") else "",
                "group": bool(mt.get("is_group_match")), "completed_at": mt.get("completed_at") or "",
            })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*")
    ap.add_argument("--from-sheet", type=Path, help="a sheet tab CSV whose cells hold challonge.com links")
    args = ap.parse_args()
    urls = list(args.urls)
    if args.from_sheet:
        text = args.from_sheet.read_text()
        urls += re.findall(r"https?://(?:[\w-]+\.)?challonge\.com/[\w/-]+", text)
    OUT.mkdir(parents=True, exist_ok=True)
    out_csv = OUT / "matches.csv"
    existing = list(csv.DictReader(open(out_csv))) if out_csv.exists() else []
    rows = [r for r in existing if r["bracket"] not in {u.rstrip("/").split("/")[-1] for u in urls}]
    for u in dict.fromkeys(urls):
        slug = u.rstrip("/").split("/")[-1]
        state = get_state(u)
        if state is None:
            print(f"FAIL {u}", file=sys.stderr)
            continue
        ms = matches(slug, state)
        rows += ms
        print(f"OK {slug}: {len(ms)} matches, {sum(r['state'] == 'complete' for r in ms)} complete")
    if rows:
        with open(out_csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {out_csv}: {len(rows)} matches")


if __name__ == "__main__":
    main()
