# KQ tournament sheets and HiveMind cache

Data for [KQTrueSkill](https://github.com/rrenaud/KQTrueSkill) (Killer Queen arcade ratings,
https://rrenaud.github.io/KQTrueSkill/). Its refresh finds this repo at
`$KQ_DATA_ROOT/kq_tournament_sheets` and keeps it current with `scripts/refresh_all.sh fetch`.

| Path | What |
|---|---|
| `sheets/<year>-<event>/*.csv` | Team and sign-up sheets from community Google Sheets, scrubbed of contact details (emails, phone numbers, payment handles, contact columns) by `scripts/scrub_pii.py` |
| `sheets_index.csv` | Which sheet belongs to which HiveMind tournament |
| `hivemind/` | HiveMind tournaments, teams and rosters (`raw/*.json` as the public API returns them; `tournaments.csv`, `rosters.csv`) |
| `challonge/` | Challonge bracket matches and top-3 placements |
| `cache/hivemind/` | Public HiveMind API responses: the game list's pages (every game after the 2026-01-15 export), games per tournament match, matches, players and teams per tournament |
| `cache/challonge/` | Challonge bracket pages |
| `master_calendar/` | The community event calendar, as CSV |
| `scripts/` | The original download and scrubbing scripts; the fetch now lives in KQTrueSkill (`kqtrueskill/fetch/`) |

Not published: links to the original Google Sheets (`sheet_sources.csv`, `sheets.tsv`,
`cache/sheet_links/`), because the sheets themselves still hold the contact details removed here.
