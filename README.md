# KQ tournament sheets and HiveMind cache

Data for [KQTrueSkill](https://github.com/rrenaud/KQTrueSkill) (Killer Queen arcade ratings,
https://rrenaud.github.io/KQTrueSkill/). Its refresh finds this repo at
`$KQ_DATA_ROOT/kq_tournament_sheets` and keeps it current with `scripts/refresh_all.sh fetch`.

| Path | What |
|---|---|
| `sheets/<year>-<event>/*.csv` | Team and sign-up sheets from community Google Sheets, scrubbed of contact details (emails, phone numbers, payment handles, contact columns) by `scripts/scrub_pii.py` |
| `sheets_index.csv`, `sheets.tsv` | Which Google Sheet (with its link) belongs to which HiveMind tournament |
| `hivemind/` | HiveMind tournaments, teams and rosters (`raw/*.json` as the public API returns them; `tournaments.csv`, `rosters.csv`) |
| `challonge/` | Challonge bracket matches and top-3 placements |
| `cache/hivemind/` | Public HiveMind API responses: the game list's pages (every game after the 2026-01-15 export), games per tournament match, matches, players and teams per tournament |
| `cache/challonge/` | Challonge bracket pages |
| `cache/youtube_captions/` | YouTube auto-captions (word-timed json3, gzipped) of HiveMind tournament videos, with a per-video `status.jsonl`; fetched by `queen_inference/fetch_captions.py` |
| `queen_inference/` | Guessing each team's queen from stream commentary; see its `PLAN.md` |
| `master_calendar/` | The community event calendar ([sheet](https://docs.google.com/spreadsheets/d/1G0RuJ5_F5k8bGu4u9VvFwcqmFFkTRYMl8O7WLTf9oTA)), as CSV |
| `scripts/` | The original download and scrubbing scripts; the fetch now lives in KQTrueSkill (`kqtrueskill/fetch/`) |

Not published, to keep personal details off GitHub: full spreadsheet downloads (`*.xlsx`), whose
contact columns are scrubbed from the CSVs here, and the hyperlinks scraped from inside the sheets
(`cache/sheet_links/`, `challonge/sheet_links.csv`), a few of which point at individuals' social
profiles. The sheets themselves are public and linked from `sheets_index.csv`.
