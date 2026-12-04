"""Mine other names a player goes by, so caster speech can be matched to HiveMind rosters.

Two sources:
- HiveMind: every name the same user (a linked account) registered under, across every
  cached tournament ("Von Ghoul" is also "Dan", "Corene" is also "C-5").
- The tournament's team sheet (sheets_index.csv links it): teams are matched to HiveMind
  teams by name, then players within a team by name similarity. If exactly one player is
  left unmatched on each side, they are paired by elimination ("Keith" <-> "Keef"). A 👑 in
  the sheet is kept as a queen mark.
"""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HM = ROOT / "cache" / "hivemind"


def clean(name: str) -> str:
    """Display form: drop emoji, symbols and scene tags like "[phl]"."""
    s = re.sub(r"\[[^\]]*\]", "", name)
    s = "".join(c for c in s if unicodedata.category(c)[0] in "LNZ" or c in "-'. ")
    return re.sub(r"\s+", " ", s).strip()


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", clean(name).lower()).strip()


@lru_cache(maxsize=1)
def hivemind_names() -> dict[int, Counter]:
    """user id -> Counter of names they registered under, over all cached tournaments."""
    names: dict[int, Counter] = defaultdict(Counter)
    for f in HM.glob("players_by_tournament/*.json"):
        d = json.loads(f.read_text())
        for p in d if isinstance(d, list) else d.get("results", []):
            if p.get("user") and p.get("name"):
                names[p["user"]][clean(p["name"])] += 1
    return names


def sheet_dir(tournament_id: int) -> Path | None:
    for r in csv.DictReader((ROOT / "sheets_index.csv").open()):
        if r["hivemind_tournament_id"] == str(tournament_id):
            d = ROOT / "sheets" / f"{r['year']}-{r['tournament']}"
            if d.is_dir():
                return d
    return None


def sheet_teams(tournament_id: int) -> dict[str, list[str]]:
    """Team name -> raw player cells, from every CSV of the linked sheet that has a
    header row with a "Team..." and a "Player..." column."""
    d = sheet_dir(tournament_id)
    teams: dict[str, list[str]] = defaultdict(list)
    for f in sorted(d.glob("*.csv")) if d else []:
        rows = list(csv.reader(f.open(encoding="utf-8", errors="replace")))
        for i, row in enumerate(rows):
            low = [c.strip().lower() for c in row]
            tcol = next((j for j, c in enumerate(low) if c.startswith("team")), None)
            pcol = next((j for j, c in enumerate(low) if c.startswith("player")), None)
            if tcol is None or pcol is None:
                continue
            team = ""
            for r in rows[i + 1:]:
                if len(r) <= max(tcol, pcol):
                    continue
                if r[tcol].strip():
                    team = " ".join(r[tcol].split())
                if team and r[pcol].strip():
                    teams[team].append(r[pcol].strip())
            break
    return teams


def _sim(a: str, b: str) -> float:
    ka, kb = key(a), key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb or ka.split()[0] == kb.split()[0]:
        return 1.0
    if min(len(ka), len(kb)) >= 3 and (ka.startswith(kb) or kb.startswith(ka)):
        return 0.9
    return SequenceMatcher(None, ka, kb).ratio()


def _greedy(left: list[str], right: list[str], threshold: float) -> dict[int, int]:
    pairs = sorted(((_sim(a, b), i, j) for i, a in enumerate(left) for j, b in enumerate(right)), reverse=True)
    out, used = {}, set()
    for s, i, j in pairs:
        if s >= threshold and i not in out and j not in used:
            out[i] = j
            used.add(j)
    return out


def attach(tournament_id: int, roster: dict[int, list[dict]], team_names: dict[int, str],
           users: dict[int, int]) -> dict[int, list[str]]:
    """Add "aliases" to each player dict in roster (team id -> players; players carry
    "player_id" and "name"); users maps player_id -> HiveMind user id. Returns team id ->
    names the sheet marks with 👑."""
    hm = hivemind_names()
    for players in roster.values():
        for p in players:
            names = hm.get(users.get(p["player_id"]), Counter())
            p["aliases"] = sorted({n for n in names if key(n) and key(n) != key(p["name"])})
    sheet = sheet_teams(tournament_id)
    tids = [t for t in roster if roster[t]]
    sheet_names = list(sheet)
    team_map = _greedy([team_names.get(t, "") for t in tids], sheet_names, 0.6)
    queens: dict[int, list[str]] = {}
    for i, j in team_map.items():
        players, cells = roster[tids[i]], sheet[sheet_names[j]]
        pm = _greedy([p["name"] for p in players], cells, 0.75)
        left = [i2 for i2 in range(len(players)) if i2 not in pm]
        right = [j2 for j2 in range(len(cells)) if j2 not in pm.values()]
        if len(left) == 1 and len(right) == 1:
            pm[left[0]] = right[0]  # by elimination
        for i2, j2 in pm.items():
            p, cell = players[i2], cells[j2]
            if key(cell) and key(cell) != key(p["name"]) and clean(cell) not in p["aliases"]:
                p["aliases"].append(clean(cell))
            if "👑" in cell:
                queens.setdefault(tids[i], []).append(p["name"])
    return queens
