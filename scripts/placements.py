"""Top-3 placements for every cached tournament, from its final elimination bracket.

Challonge brackets (cache/challonge/module): in the tournament's elimination
bracket with the most teams, the last completed match of the highest winners'
round is the grand final (its winner 1st, loser 2nd). 3rd is the loser of the
losers' final (the most negative round) in double elimination, or the
third-place match / both semifinal losers (tied) in single elimination.

HiveMind-run brackets (cache/hivemind/matches_by_tournament): matches carry
winner_place / loser_place directly.

Writes challonge/placements.csv: tournament_id, tournament, date, source,
bracket, place, team.

    python scripts/placements.py
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import challonge_fetch as cf  # noqa: E402
import kqcache  # noqa: E402

ELIM = ("double elimination", "single elimination")


def challonge_places(rows: list[dict], kind: str) -> list[tuple[int, str]]:
    done = [r for r in rows if r["state"] == "complete" and r["winner"]]
    if not done:
        return []
    loser = lambda r: r["team2"] if r["winner"] == r["team1"] else r["team1"]  # noqa: E731
    top = max(int(r["round"]) for r in done)
    final = max((r for r in done if int(r["round"]) == top), key=lambda r: (r["completed_at"], int(r["match_id"])))
    out = [(1, final["winner"]), (2, loser(final))]
    if kind == "double elimination":
        neg = [r for r in done if int(r["round"]) < 0]
        if neg:
            low = min(int(r["round"]) for r in neg)
            lf = [r for r in neg if int(r["round"]) == low]
            if len(lf) == 1 and loser(lf[0]) not in (final["winner"], loser(final)):
                out.append((3, loser(lf[0])))
    else:
        semis = [r for r in done if int(r["round"]) == top - 1]
        out += [(3, loser(r)) for r in semis if loser(r) not in (final["winner"], loser(final))]
    return out


def main() -> None:
    ch_rows = list(csv.DictReader(open(kqcache.ROOT / "challonge" / "matches.csv")))
    by_bracket: dict[str, list[dict]] = defaultdict(list)
    for r in ch_rows:
        by_bracket[r["challonge_url"]].append(r)
    by_tour: dict[str, list[str]] = defaultdict(list)
    for url, rs in by_bracket.items():
        by_tour[rs[0]["hm_tournament_id"]].append(url)

    out = []
    for tid, urls in by_tour.items():
        best = None
        for url in urls:
            state = json.loads(cf.cache_path(url).read_text())
            kind = (cf.find_key(state, "tournament") or {}).get("tournament_type")
            if kind not in ELIM:
                continue
            rs = by_bracket[url]
            teams = {t for r in rs for t in (r["team1"], r["team2"]) if t}
            if best is None or len(teams) > best[0]:
                best = (len(teams), url, kind, rs)
        if best:
            r0 = best[3][0]
            for place, team in challonge_places(best[3], best[2]):
                out.append({"tournament_id": tid, "tournament": r0["hm_tournament"], "date": r0["date"],
                            "source": "challonge", "bracket": r0["hm_bracket"] if len(urls) == 1 else best[1].rsplit("/", 1)[-1],
                            "place": place, "team": team})

    have = {o["tournament_id"] for o in out}
    for f in (kqcache.CACHE / "hivemind" / "matches_by_tournament").glob("*.json"):
        ms = json.loads(f.read_text())
        if not isinstance(ms, list) or f.stem in have:
            continue
        # only the final bracket: the elimination bracket with the most matches that names a winner
        size = defaultdict(int)
        has_winner = set()
        for m in ms:
            b = m.get("bracket_info") or {}
            if b.get("stage_type") in ("double_elim", "single_elim"):
                size[b.get("id")] += 1
                if str(m.get("winner_place")) == "1":
                    has_winner.add(b.get("id"))
        main_bracket = max(has_winner, key=lambda b: size[b]) if has_winner else None
        places = {}
        for m in ms:
            if str(m.get("is_complete")) != "True" or (m.get("bracket_info") or {}).get("id") != main_bracket:
                continue
            blue = (m.get("blue_team_info") or {}).get("name")
            gold = (m.get("gold_team_info") or {}).get("name")
            bs, gs = int(m.get("blue_score") or 0), int(m.get("gold_score") or 0)
            win, lose = (blue, gold) if bs > gs else (gold, blue)
            for team, place in ((win, m.get("winner_place")), (lose, m.get("loser_place"))):
                if place not in (None, "None", "") and int(place) <= 3 and team:
                    places.setdefault(int(place), set()).add(team)
        t = (ms[0].get("tournament") or {}) if ms else {}
        for place, teams in sorted(places.items()):
            for team in sorted(teams):
                out.append({"tournament_id": f.stem, "tournament": t.get("name"), "date": t.get("date"),
                            "source": "hivemind", "bracket": "", "place": place, "team": team})

    path = kqcache.ROOT / "challonge" / "placements.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(sorted(out, key=lambda o: (str(o["date"]), str(o["tournament_id"]), o["place"])))
    print(f"wrote {path}: {len(out)} placements in {len({o['tournament_id'] for o in out})} tournaments")


if __name__ == "__main__":
    main()
