"""Find Challonge brackets that HiveMind doesn't link, fetch them, and sanity-check them.

Sources of Challonge links:
  1. Team sheets: each workbook in sheets.tsv (plus --extra-sheet ids) is downloaded in memory,
     and only its hyperlinks and challonge.com URLs are kept, in cache/sheet_links/<sheet id>.json.
     The workbook itself is never written to disk (it holds contact details).
  2. HiveMind tournament descriptions in hivemind/raw/raw_tournaments_*.json.
  3. URLs given on the command line.
Brackets already in challonge/matches.csv (linked from HiveMind) are skipped.

Each new bracket is fetched through challonge_fetch.get_state (cached, 1 request / 3 s) and checked:
tournament name, start/completion dates, state, team count, completed matches, empty or tied scores,
duplicate team names, and team-name overlap with the source sheet's rosters and with HiveMind teams
active within a week of the bracket.

    python scripts/challonge_discover.py [--check-cached]
    python scripts/challonge_discover.py --extra-sheet 1dSjBfFluElaXvLCKGqlkT7LphzswGvfr36egWd85GmQ:2021-bb-remix
writes challonge/discovered_brackets.csv, challonge/discovered_matches.csv, challonge/sheet_links.csv.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import challonge_fetch as cf  # noqa: E402
import kqcache  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "challonge"
CH_RE = re.compile(r"https?://(?:[\w-]+\.)?challonge\.com/(?:[a-z]{2}/)?[\w-]+(?:/[\w-]+)?", re.I)
# challonge.com/events/<id> pages list an event's brackets but sit behind a bot check, like org
# and community pages; they are reported in sheet_links.csv and not fetched.
NOT_BRACKETS = {"tournaments", "users", "communities", "settings", "login", "signup", "search", "events", "module"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def canon(url: str) -> str | None:
    """https://[org.]challonge.com/<bracket>, or None for a non-bracket page."""
    u = url.split("?")[0].split("#")[0].rstrip("/")
    m = re.match(r"https?://(?:www\.)?((?:[\w-]+\.)?)challonge\.com/(?:[a-z]{2}/)?([\w-]+)(?:/([\w-]+))?", u, re.I)
    if not m:
        return None
    org, first, second = m.group(1).rstrip("."), m.group(2), m.group(3)
    if first.lower() in NOT_BRACKETS:
        return None
    if second and second.lower() not in {"module", "standings", "participants", "log", "stations"}:
        return None
    return cf.bracket_url(first, org or None)


# ---------- sources ----------
def sheet_links(sheet_id: str) -> dict:
    """Hyperlinks and Challonge URLs from one Google Sheet, cached; the workbook is not kept."""
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx"

    def fetch():
        data = kqcache.read_url(url, accept="*/*")
        if not data.startswith(b"PK"):
            raise ValueError("not an xlsx (sheet private or gone?)")
        z = zipfile.ZipFile(io.BytesIO(data))
        names = {}
        try:
            wbx = z.read("xl/workbook.xml").decode()
            rels = z.read("xl/_rels/workbook.xml.rels").decode()
            rid_target = dict(re.findall(r'Id="(rId\d+)"[^>]*Target="([^"]+)"', rels)) | \
                         {a: b for b, a in re.findall(r'Target="([^"]+)"[^>]*Id="(rId\d+)"', rels)}
            for name, rid in re.findall(r'<sheet [^>]*name="([^"]+)"[^>]*r:id="(rId\d+)"', wbx):
                names["xl/" + rid_target.get(rid, "").lstrip("/").removeprefix("xl/")] = name
        except KeyError:
            pass
        links = []
        for f in z.namelist():
            text = z.read(f).decode("utf-8", "replace") if f.endswith((".xml", ".rels")) else ""
            if f.startswith("xl/worksheets/_rels/"):
                sheet = names.get("xl/worksheets/" + Path(f).name.removesuffix(".rels"), Path(f).name)
                for t in re.findall(r'Target="([^"]+)"[^>]*TargetMode="External"', text):
                    links.append({"tab": sheet, "url": t.replace("&amp;", "&"), "via": "hyperlink"})
            if f == "xl/sharedStrings.xml":
                for t in CH_RE.findall(text):
                    links.append({"tab": "(cell text)", "url": t, "via": "text"})
        seen, out = set(), []
        for l in links:
            k = (l["tab"], l["url"])
            if k not in seen:
                seen.add(k)
                out.append(l)
        return {"sheet_id": sheet_id, "links": out}

    return kqcache.get(kqcache.CACHE / "sheet_links" / f"{sheet_id}.json", url, fetch) or {"links": [], "error": True}


def hivemind_description_links() -> list[tuple[int, str, str]]:
    out = []
    for f in sorted((ROOT / "hivemind/raw").glob("raw_tournaments_*.json")):
        data = json.loads(f.read_text())
        items = data.get("results", data) if isinstance(data, dict) else data
        for t in items:
            for u in CH_RE.findall(json.dumps(t)):
                out.append((t.get("id"), t.get("name", ""), u))
    return out


def sheet_team_names(slug: str) -> set[str]:
    names = set()
    for f in (ROOT / "sheets" / slug).glob("*.csv"):
        for row in csv.reader(open(f, encoding="utf-8", errors="replace")):
            for c in row:
                c = c.strip()
                if 3 <= len(c) <= 60 and not re.fullmatch(r"[\d\s:/.-]+", c):
                    names.add(norm(c))
    return names


# ---------- checks ----------
def bracket_info(state: dict) -> dict:
    t = cf.find_key(state, "tournament") or {}
    if not isinstance(t, dict):
        t = {}
    return {k: t.get(k) for k in ("name", "state", "started_at", "completed_at", "start_at", "tournament_type", "game_name",
                                   "participants_count", "created_at")}


def check(url: str, state: dict, sheet_names: set[str], hm_by_day: dict) -> tuple[dict, list[dict]]:
    slug = url.rstrip("/").split("/")[-1]
    ms = cf.matches(slug, state)
    info = bracket_info(state)
    teams = sorted({x for m in ms for x in (m["team1"], m["team2"]) if x})
    parts = [p.get("display_name") or p.get("name") for p in (cf.find_key(state, "participants") or [])]
    complete = [m for m in ms if m["state"] == "complete"]
    # the /module state carries no name or dates, so date the bracket by its matches
    times = sorted(m["completed_at"] for m in ms if m["completed_at"])
    day = times[0][:10] if times else ""
    issues = []
    if not ms:
        issues.append("no matches")
    if ms and len(complete) < len(ms):
        issues.append(f"{len(ms) - len(complete)} matches not complete")
    zero = sum(1 for m in complete if int(m["score1"] or 0) == 0 and int(m["score2"] or 0) == 0)
    if zero:
        issues.append(f"{zero} complete matches with no score")
    # round-robin pools often play a fixed number of games, so a 2-2 draw with no winner is normal there
    elim = "elimination" in str(info.get("tournament_type") or "")
    ties = sum(1 for m in complete if m["score1"] == m["score2"] and int(m["score1"] or 0) > 0 and elim)
    if ties:
        issues.append(f"{ties} tied scores in elimination")
    nowin = sum(1 for m in complete if not m["winner"] and elim)
    if nowin:
        issues.append(f"{nowin} elimination matches with no winner")
    dup = [n for n, c in Counter(norm(p) for p in parts if p).items() if c > 1]
    if dup:
        issues.append(f"duplicate team names: {len(dup)}")
    if info.get("game_name") and "killer" not in str(info.get("game_name")).lower():
        issues.append(f"game is {info.get('game_name')}")
    tn = {norm(t) for t in teams}
    sheet_overlap = len(tn & sheet_names) if sheet_names else None
    hm_overlap, hm_best = 0, ""
    if day:
        d0 = datetime.fromisoformat(day)
        cand = Counter()
        for k in range(-7, 8):
            for tid, names in hm_by_day.get((d0 + timedelta(days=k)).strftime("%Y-%m-%d"), {}).items():
                cand[tid] = max(cand[tid], len(tn & names))
        if cand:
            hm_best, hm_overlap = cand.most_common(1)[0]
    row = dict(url=url, name=info.get("name") or "", date=day, state=info.get("state") or "",
               type=info.get("tournament_type") or "", game=info.get("game_name") or "",
               teams=len(parts) or len(teams), matches=len(ms), complete=len(complete),
               sheet_team_overlap="" if sheet_overlap is None else sheet_overlap,
               hm_team_overlap=hm_overlap, hm_overlap_tournament=hm_best if hm_overlap else "",
               issues="; ".join(issues) or "ok")
    for m in ms:
        m["url"] = url
    return row, ms


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*")
    ap.add_argument("--extra-sheet", action="append", default=[], help="<sheet id>[:<label>] not in sheets.tsv")
    ap.add_argument("--check-cached", action="store_true",
                    help="also run the checks on every bracket already cached (HiveMind-linked ones too)")
    args = ap.parse_args()

    sheets = [(f"{y}-{s}", i) for y, s, i in (l.split("\t") for l in (ROOT / "sheets.tsv").read_text().splitlines() if l.strip())]
    sheets += [(e.split(":", 1)[1] if ":" in e else e, e.split(":")[0]) for e in args.extra_sheet]

    cands: dict[str, list[str]] = defaultdict(list)   # bracket url -> provenance
    sheet_of: dict[str, str] = {}
    link_rows = []
    for slug, sid in sheets:
        res = sheet_links(sid)
        if res.get("error"):
            print(f"  sheet {slug}: could not read")
        for l in res["links"]:
            link_rows.append({"sheet": slug, "sheet_id": sid, **l})
            c = canon(l["url"]) if "challonge" in l["url"].lower() else None
            if c:
                cands[c].append(f"sheet {slug}")
                sheet_of.setdefault(c, slug)
    for tid, name, u in hivemind_description_links():
        c = canon(u)
        if c:
            cands[c].append(f"hivemind description {tid} {name}")
    for u in args.urls:
        c = canon(u)
        if c:
            cands[c].append("command line")

    known = set()
    mfile = OUT / "matches.csv"
    if mfile.exists():
        for r in csv.DictReader(open(mfile)):
            known.add(r["bracket"].lower())
            if r.get("challonge_url"):
                known.add(r["challonge_url"].rstrip("/").split("/")[-1].lower())

    # HiveMind team names by tournament date, to spot brackets HiveMind does have under another name
    tours = {int(r["tournament_id"]): r["date"] for r in csv.DictReader(open(ROOT / "hivemind/tournaments.csv"))}
    hm_by_day: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    for t in json.loads((ROOT / "hivemind/raw/team.json").read_text()):
        d = tours.get(int(t["tournament"]))
        if d:
            hm_by_day[d][int(t["tournament"])].add(norm(t["name"]))

    rows, all_ms = [], []
    new = {u: p for u, p in cands.items() if u.rstrip("/").split("/")[-1].lower() not in known}
    print(f"{len(cands)} Challonge brackets linked from sheets/descriptions; {len(new)} not already linked from HiveMind")
    for u, prov in sorted(new.items()):
        state = cf.get_state(u)
        if state is None:
            rows.append(dict(url=u, issues="fetch failed (private, deleted or renamed?)", source="; ".join(dict.fromkeys(prov))))
            print(f"  FAIL {u}")
            continue
        slug = sheet_of.get(u)
        row, ms = check(u, state, sheet_team_names(slug) if slug else set(), hm_by_day)
        row["source"] = "; ".join(dict.fromkeys(prov))
        rows.append(row)
        all_ms += ms
        print(f"  {row['date']} {row['name']!r}: {row['teams']} teams, {row['complete']}/{row['matches']} complete; {row['issues']}")

    if args.check_cached:
        checked = []
        for f in sorted((kqcache.CACHE / "challonge" / "module").glob("*/*.json")):
            state = json.loads(f.read_text())
            if not isinstance(state, dict) or "_error" in state:
                continue
            org = f.parent.name
            u = cf.bracket_url(f.stem, None if org == "_" else org)
            row, _ = check(u, state, set(), {})
            checked.append(row)
        with open(OUT / "bracket_checks.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["url", "date", "state", "type", "teams", "matches", "complete", "issues"],
                               extrasaction="ignore")
            w.writeheader()
            w.writerows(sorted(checked, key=lambda r: r["date"]))
        bad = [r for r in checked if r["issues"] != "ok"]
        print(f"checked {len(checked)} cached brackets: {len(bad)} with issues -> {OUT/'bracket_checks.csv'}")
        for k, v in Counter(i.split(":")[0].lstrip("0123456789 ") for r in bad for i in r["issues"].split("; ")).most_common():
            print(f"  {v:4d} {k}")

    OUT.mkdir(exist_ok=True)
    cols = ["url", "name", "date", "state", "type", "game", "teams", "matches", "complete",
            "sheet_team_overlap", "hm_team_overlap", "hm_overlap_tournament", "issues", "source"]
    with open(OUT / "discovered_brackets.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r.get("date") or ""))
    if all_ms:
        with open(OUT / "discovered_matches.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["url"] + [k for k in all_ms[0] if k != "url"])
            w.writeheader()
            w.writerows(all_ms)
    with open(OUT / "sheet_links.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["sheet", "sheet_id", "tab", "via", "url"])
        w.writeheader()
        w.writerows(link_rows)
    print(f"wrote {OUT/'discovered_brackets.csv'} ({len(rows)}), discovered_matches.csv ({len(all_ms)}), sheet_links.csv ({len(link_rows)})")


if __name__ == "__main__":
    main()
