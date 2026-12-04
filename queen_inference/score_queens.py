"""Guess each team's queen from how often casters say each player's name during its games.

    python queen_inference/score_queens.py --work /data/kq_audio
        -> <work>/queen_predictions.csv, <work>/video_offsets.json, and an accuracy summary
           against the queens HiveMind knows from sign-ins.

Method
1. Name variants per player: the whole name, and each word of it of 3+ letters that is
   not a common English word. A transcript word matching several players of the two teams
   in a game is ignored for that game.
2. Transcript words (and word pairs, for two-word names) are matched to variants by
   rapidfuzz ratio >= --min-ratio.
3. Video clocks drift from HiveMind's: per video, try offsets in [-search, +search] and keep
   the one where the most mentions of the two playing teams fall inside their game windows.
4. Per team, sum mentions per player over its game windows (padded by --pad seconds).
   Predicted queen = most-mentioned player. Confidence "high" when top >= --min-mentions
   and top >= --ratio x the runner-up, else "low".
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from pathlib import Path

from rapidfuzz import fuzz

HERE = Path(__file__).resolve().parent
COMMON = set("""the and for you are but not all any can had her was one our out day get has him his how man
new now old see two way who boy did its let put say she too use ace big bee bees blue gold king queen game
team good nice yes yeah okay snail berry berries warrior drone gate map win wins kill kills""".split())


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", s.lower().replace("-", " ").replace("_", " ")).strip()


try:  # English word frequency, to drop name words casters say for other reasons ("will")
    from wordfreq import zipf_frequency
except ImportError:  # pip install wordfreq; without it only the COMMON list applies
    def zipf_frequency(word: str, lang: str) -> float:
        return 0.0
MAX_ZIPF_NAME, MAX_ZIPF_ALIAS = 5.3, 4.6  # "will" 6.5, "given" 5.4 / "hero" 4.7, "dan" 4.5


def variants(name: str, alias: bool = False) -> set[str]:
    """Strings to listen for: the whole name and each 3+ letter word of it, minus common
    words. Aliases (mined, sometimes jokes like "Keith until 10 pm") get a stricter cut."""
    limit = MAX_ZIPF_ALIAS if alias else MAX_ZIPF_NAME
    n = norm(name)
    out = {n} if len(n) >= 3 else set()
    out |= {w for w in n.split() if len(w) >= 3 and w not in COMMON}
    return {v for v in out if zipf_frequency(v, "en") < limit}


def player_variants(p: dict | str) -> set[str]:
    if isinstance(p, str):
        return variants(p)
    return variants(p["name"]).union(*(variants(a, alias=True) for a in p.get("aliases", [])))


def pool_name(p: dict | str) -> str:
    return p if isinstance(p, str) else p["name"]


def load_words(path: Path) -> tuple[list[float], list[str]]:
    times, words = [], []
    for line in path.open():
        for w in json.loads(line)["words"]:
            t = norm(w[2])
            if t:
                times.append(w[0])
                words.append(t)
    return times, words


def mentions(times, words, variant_to_players: dict[str, set], min_ratio: float):
    """[(time, {player keys})] for each transcript position whose word / word pair matches a name variant."""
    by_len = defaultdict(list)
    for v in variant_to_players:
        by_len[len(v.split())].append(v)
    hits = []
    for i in range(len(words)):
        if i and words[i - 1] == "team":  # "team Brian Aston" names the team, not the player
            continue
        players = set()
        for n, vs in by_len.items():
            if i + n > len(words):
                continue
            cand = " ".join(words[i:i + n])
            for v in vs:
                if abs(len(cand) - len(v)) <= 3 and fuzz.ratio(cand, v) >= min_ratio:
                    players |= variant_to_players[v]
        if players:
            hits.append((times[i], players))
    return hits


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(HERE / "trial_manifest.json"))
    ap.add_argument("--work", required=True)
    ap.add_argument("--pad", type=float, default=20.0, help="seconds added before and after each game")
    ap.add_argument("--search", type=float, default=180.0, help="max |offset| tried per video, seconds")
    ap.add_argument("--min-ratio", type=float, default=85.0)
    ap.add_argument("--min-mentions", type=int, default=5)
    ap.add_argument("--ratio", type=float, default=2.0)
    args = ap.parse_args()

    manifest = json.loads(Path(args.manifest).read_text())
    work = Path(args.work)
    T = manifest["tournaments"]
    team_counts = defaultdict(Counter)   # (tournament, team) -> player name -> mentions
    team_games = Counter()
    offsets = {}

    for v in manifest["videos"]:
        tp = work / "transcripts" / f"{v['video_id']}.jsonl"
        if not (work / "transcripts" / f"{v['video_id']}.done").exists():
            print(f"skip {v['video_id']}: not transcribed")
            continue
        times, words = load_words(tp)
        # All name variants used anywhere in this video; per-game ambiguity is handled below.
        var_to_players = defaultdict(set)
        for g in v["games"]:
            for side in ("blue_team_id", "gold_team_id"):
                for p in T[str(g["tournament_id"])]["teams"].get(str(g[side]), {}).get("players", []):
                    for var in player_variants(p):
                        var_to_players[var].add((g["tournament_id"], g[side], p["name"]))
        for tid in {g["tournament_id"] for g in v["games"]}:
            for p in T[str(tid)].get("candidate_pool", []):
                for var in player_variants(p):
                    var_to_players[var].add((tid, None, pool_name(p)))  # team unknown: draft pool
        hits = mentions(times, words, var_to_players, args.min_ratio)  # already in time order
        hit_t = [h[0] for h in hits]

        def in_window(g, off):
            """Player keys mentioned in game g's window, shifted by off; a word that fits
            several players of the two teams is ambiguous and dropped. A pool player (team
            unknown) counts for each playing team whose roster is incomplete."""
            lo = bisect_left(hit_t, g["offset_start"] + off - args.pad)
            hi = bisect_right(hit_t, g["offset_end"] + off + args.pad)
            playing = {(g["tournament_id"], g["blue_team_id"]), (g["tournament_id"], g["gold_team_id"])}
            open_teams = [k for k in playing if not T[str(k[0])]["teams"][str(k[1])]["roster_complete"]]
            keys = []
            for i in range(lo, hi):
                roster = [k for k in hits[i][1] if k[1] is not None and k[:2] in playing]
                pool = [k for k in hits[i][1] if k[1] is None and k[0] == g["tournament_id"]]
                if len({k[2] for k in roster + pool}) != 1:
                    continue
                if roster:
                    keys.append(roster[0])
                else:
                    keys.extend((tid, team, pool[0][2]) for tid, team in open_teams)
            return keys

        best = max(range(int(-args.search), int(args.search) + 1, 5),
                   key=lambda off: (sum(len(in_window(g, off)) for g in v["games"]), -abs(off)))
        offsets[v["video_id"]] = best
        for g in v["games"]:
            for side in ("blue_team_id", "gold_team_id"):
                team_games[(g["tournament_id"], g[side])] += 1
            for (tid, team, name), c in Counter(in_window(g, best)).items():
                team_counts[(tid, team)][name] += c
        print(f"{v['video_id']}: {len(hits)} name hits, offset {best:+d}s, {len(v['games'])} games")

    # A pool player belongs to one team: keep their mentions only on the team with the most
    # per game (their own team has them in every game; an opponent, only in shared games).
    pool_names = {(int(tid), pool_name(p)) for tid, t in T.items() for p in t.get("candidate_pool", [])}
    best_team = {}
    for (tid, team), counts in team_counts.items():
        for name, c in counts.items():
            rate = (c / team_games[(tid, team)], c)
            if (tid, name) in pool_names and rate > best_team.get((tid, name), ((0, 0), None))[0]:
                best_team[(tid, name)] = (rate, team)
    for (tid, team), counts in team_counts.items():
        for name in [n for n in counts if (tid, n) in pool_names and best_team[(tid, n)][1] != team]:
            del counts[name]

    rows, right, wrong = [], Counter(), Counter()
    for (tid, team), counts in sorted(team_counts.items()):
        info = T[str(tid)]["teams"][str(team)]
        ranked = counts.most_common() + [("", 0), ("", 0)]
        (top, n1), (_, n2) = ranked[0], ranked[1]
        conf = "high" if n1 >= args.min_mentions and n1 >= args.ratio * max(n2, 1) else "low"
        known = next(iter(info["known_queens"]), "") or next(iter(info.get("sheet_queens", [])), "")
        verdict = "" if not known else ("right" if norm(known) == norm(top) else "wrong")
        if verdict:
            (right if verdict == "right" else wrong)[conf] += 1
        rows.append({"tournament_id": tid, "tournament": T[str(tid)]["name"], "team_id": team, "team": info["name"],
                     "games_on_video": team_games[(tid, team)], "predicted_queen": top, "mentions": n1,
                     "runner_up_mentions": n2, "confidence": conf, "known_queen": known, "verdict": verdict,
                     "queen_from_pool": (tid, top) in pool_names,
                     "all_mentions": "; ".join(f"{k}{'*' if (tid, k) in pool_names else ''}={c}"
                                               for k, c in counts.most_common())})
    with (work / "queen_predictions.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (work / "video_offsets.json").write_text(json.dumps(offsets, indent=1) + "\n")
    for conf in ("high", "low"):
        n = right[conf] + wrong[conf]
        print(f"{conf:>4} confidence on known queens: {right[conf]}/{n} right" if n else f"{conf:>4}: no known queens")
    unknown = [r for r in rows if not r["known_queen"]]
    print(f"new queen guesses: {sum(r['confidence'] == 'high' for r in unknown)} high, "
          f"{sum(r['confidence'] == 'low' for r in unknown)} low confidence -> {work / 'queen_predictions.csv'}")


if __name__ == "__main__":
    main()
