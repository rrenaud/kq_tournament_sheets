"""Cross-check tournament matches across HiveMind matches, HiveMind games and Challonge.

One row per HiveMind match (from the cached match lists) with:
  hm_score      blue-gold set score HiveMind recorded for the match
  hm_games      games in game.csv carrying that tournament_match_id
  ch_score      the linked Challonge match's score (by linked_match_id), team order matched by name
  status        agrees | missing games | extra games | score differs | no games
and Challonge matches with no HiveMind match appended as "only in Challonge".
Writes challonge/crosscheck.csv and prints a summary plus the worst tournaments.

    python scripts/crosscheck_matches.py
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kqcache  # noqa: E402

GAMES_CSV = Path.home() / "projects/KQ_hivemind_data/unfiltered_partitioned/game.csv"


def as_int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def main() -> None:
    g = pd.read_csv(GAMES_CSV, usecols=["id", "tournament_match_id", "start_time"])
    data_end = g.start_time.str[:10].max()  # the game export stops here; later events can't be checked
    print(f"game export ends {data_end}; only tournaments before it are compared")
    games_per_match = g.dropna().tournament_match_id.astype(int).value_counts().to_dict()

    ch = pd.read_csv(kqcache.ROOT / "challonge" / "matches.csv", dtype={"match_id": str})
    ch_by_id = {r.match_id: r for r in ch.itertuples()}

    rows, linked = [], set()
    for f in sorted((kqcache.CACHE / "hivemind" / "matches_by_tournament").glob("*.json")):
        ms = json.loads(f.read_text())
        if not isinstance(ms, list):
            continue
        for m in ms:
            if str(m.get("is_warmup")) == "True":
                continue
            t = m.get("tournament") or {}
            if str(t.get("date") or "9999") > data_end:
                continue
            blue = (m.get("blue_team_info") or {}).get("name") or ""
            gold = (m.get("gold_team_info") or {}).get("name") or ""
            bs, gs = as_int(m.get("blue_score")) or 0, as_int(m.get("gold_score")) or 0
            n = games_per_match.get(int(m["id"]), 0)
            c = ch_by_id.get(str(m.get("linked_match_id") or ""))
            ch_score = ""
            if c is not None:
                linked.add(c.match_id)
                s1, s2 = int(c.score1), int(c.score2)
                # put Challonge's score in HiveMind's blue/gold order
                if str(c.team1).strip().lower() == gold.strip().lower():
                    s1, s2 = s2, s1
                ch_score = f"{s1}-{s2}"
            if bs + gs == 0 and n == 0:
                continue  # never played or never reported
            if c is not None and ch_score not in (f"{bs}-{gs}", f"{gs}-{bs}"):
                status = "score differs"
            elif n == 0:
                status = "no games"
            elif n < bs + gs:
                status = "missing games"
            elif n > bs + gs:
                status = "extra games"
            else:
                status = "agrees"
            rows.append({"tournament_id": t.get("id"), "tournament": t.get("name"), "match_id": m["id"],
                         "bracket": (m.get("bracket_info") or {}).get("name"), "blue": blue, "gold": gold,
                         "hm_score": f"{bs}-{gs}", "hm_games": n, "ch_score": ch_score, "status": status})

    tour_name = {r.hm_tournament_id: r.hm_tournament for r in ch.itertuples()}
    for r in ch[(ch.state == "complete") & ~ch.match_id.isin(linked) & (ch.date <= data_end)].itertuples():
        rows.append({"tournament_id": r.hm_tournament_id, "tournament": tour_name.get(r.hm_tournament_id),
                     "match_id": f"challonge:{r.match_id}", "bracket": r.hm_bracket, "blue": r.team1,
                     "gold": r.team2, "hm_score": "", "hm_games": 0, "ch_score": f"{r.score1}-{r.score2}",
                     "status": "only in Challonge"})

    out = kqcache.ROOT / "challonge" / "crosscheck.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    df = pd.DataFrame(rows)
    print(f"wrote {out}: {len(df)} matches")
    print(df.status.value_counts().to_string())
    hm = df[df.hm_score != ""].copy()
    played = hm.hm_score.str.split("-").apply(lambda s: int(s[0]) + int(s[1]))
    print(f"\ngames by set score: {played.sum()}, recorded in HiveMind: {hm.hm_games.sum()}, "
          f"missing: {(played - hm.hm_games).clip(lower=0).sum()}")
    hm["missing"] = (played - hm.hm_games).clip(lower=0)
    worst = hm.groupby(["tournament_id", "tournament"]).agg(matches=("match_id", "size"), missing=("missing", "sum"),
                                                           games=("hm_games", "sum")).sort_values("missing", ascending=False)
    print("\nmost missing games:")
    print(worst.head(12).to_string())


if __name__ == "__main__":
    main()
