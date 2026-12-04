# Queen inference from tournament stream audio: execution plan

Goal: find who queened for each tournament team that HiveMind can't tell us (the queen never
signed in on the cabinet), by transcribing the YouTube streams of bracket games and counting
how often casters say each player's name. Queens get named far more than drones. The output is
suggested 👑 marks for `sheets/<year>-<event>/*.csv`, the convention used in this repo.

The trial is 10 videos (50.3 h of audio, 397 bracket game windows). It runs on a machine with
a decent GPU; nothing in it needs this machine.

## What is already done (on the machine that built this)

- **Video index.** HiveMind lists tournament streams at
  `https://kqhivemind.com/api/tournament/video/?page=N`: cabinet, YouTube id, UTC start, length.
  There are 679 videos (2,580 h, 260 tournaments), cached in
  `kq_stream_highlights/cache/tournament_videos/all_videos.jsonl`. A game maps to a video
  time as `game.start_time - video.start_time` on the same cabinet; no searching is needed.
- **`rank_tournaments.py`.** Scores tournaments by team-games on video whose team has no
  known queen. Ground truth comes from game sign-ins: HiveMind `player_id` 1 is the gold
  queen and 2 the blue queen.
- **`trial_manifest.json`**, built by `build_manifest.py`. It is self-contained, so the
  trial machine needs no HiveMind access. Per video it lists the URL and its bracket games,
  each with the offset into the video, both team ids, the winner and the win condition. Per
  tournament it lists each team's roster and `known_queens`, which hold the sign-in ground
  truth.
- **`transcribe.py`** downloads audio and runs faster-whisper with word timestamps.
  **`score_queens.py`** counts name mentions per team and writes predictions plus accuracy
  against the known queens. The scorer passed a synthetic test that injected names with
  +40 s of clock drift: 19 of 19 planted queens were recovered, including draft teams.

## Trial set

| Tournament (HiveMind id) | Videos | Bracket games on video | Teams with a known queen | Role |
|---|---|---|---|---|
| Spring Queening 2026 (849) | 4 (11.3 h) | 116 | 12 / 16 | accuracy check |
| SQ 2026 Sunday Draft (889) | 2 (15.8 h) | 147 | 5 / 10 | new queens, draft |
| SQ 2025 Sunday Draft (654) | 2 (14.4 h) | 79 | 4 / 9 | new queens, draft |
| FPKQL Seattle S13 (820) | 2 (8.8 h) | 55 | 3 / 13 | new queens |

Draft tournaments register only captains on HiveMind, so their teams have 0–3 known players.
For those, the manifest's `candidate_pool` is the roster of the companion event (849 for 889,
575 for 654). The scorer assigns each pool player to the team whose games carry the most of
their mentions per game. Captains often queen: 5 of the 10 known draft queens are captains.

## Steps on the trial machine

1. **Set up.** You need Python 3.10+, ffmpeg, and an NVIDIA GPU with CUDA 12 / cuDNN 9 for
   faster-whisper (CPU works but is about 20x slower).

   ```bash
   git clone https://github.com/rrenaud/kq_tournament_sheets && cd kq_tournament_sheets
   python -m venv .venv && . .venv/bin/activate
   pip install -U yt-dlp faster-whisper rapidfuzz wordfreq
   ```

2. **Download audio first** (network-bound, resumable, about 3 GB). Downloads sleep 5–10 s of
   random jitter between videos. If YouTube demands a sign-in, add
   `--cookies-from-browser firefox` (or chrome). Keep `yt-dlp` current (`pip install -U yt-dlp`);
   stale versions are the usual cause of 403s.

   ```bash
   python queen_inference/transcribe.py --work ~/kq_audio --download-only
   ```

3. **Pilot one short video** to check speed and quality before committing 50 h:

   ```bash
   python queen_inference/transcribe.py --work ~/kq_audio --only cedqS6e8yN0
   grep -o '"text": "[^"]*"' ~/kq_audio/transcripts/cedqS6e8yN0.jsonl | head -50
   ```

   - **Commentary check.** Confirm the transcript has caster commentary that names
     players, not just crowd noise or music. If a stream has no casters, drop it.
   - **Model choice.** Defaults are `--model large-v3 --compute-type float16`, which wants
     about 10 GB of VRAM. On 4–8 GB use `--model medium --compute-type int8_float16`; on CPU
     use `--device cpu --compute-type int8 --model small`.
   - **Rough speed** (with VAD): large-v3 on a 3090/4090 runs about 30–60x realtime, so
     about 1–2 h for the trial. Medium int8 on a small laptop GPU runs about 8–15x, so
     about 4–6 h.

4. **Transcribe the rest** (resumable; finished videos are skipped):

   ```bash
   nohup python queen_inference/transcribe.py --work ~/kq_audio > ~/kq_audio/transcribe.log 2>&1 &
   ```

5. **Score:**

   ```bash
   python queen_inference/score_queens.py --work ~/kq_audio
   ```

   It prints per-video name-hit counts and the clock offset it chose, then accuracy on the
   known queens split by confidence. It writes `~/kq_audio/queen_predictions.csv` and
   `~/kq_audio/video_offsets.json`. Tuning flags: `--pad`, `--search`, `--min-ratio`,
   `--min-mentions`, `--ratio`.

6. **Push results back to this repo** as `queen_inference/results/trial/`:
   - `queen_predictions.csv` and `video_offsets.json`;
   - the transcripts, gzipped (`gzip -k transcripts/*.jsonl`; expect about 20 MB raw, 5 MB gzipped). Commit
     them if under about 50 MB in total, otherwise put them on Drive and commit only a pointer;
   - a short `NOTES.md` covering the model used, wall time per hour of audio, which streams
     had no casting, and the accuracy lines the scorer printed.

## Findings so far (2026-12-03, from YouTube auto-captions, no audio)

- **Free transcripts exist for most videos.** `yt-dlp --skip-download --write-auto-subs
  --sub-langs en-orig,en --sub-format json3` returned word-timed captions for 7 of the 10
  trial videos, at one small request each. b9Xy_2YAjSM and both FPKQL videos have none.
  `fetch_captions.py` fetches them slowly for every tournament video into
  `cache/youtube_captions/` (resumable; 23 of 676 attempted so far, 12 with captions).
  `captions_to_transcripts.py` converts them for `score_queens.py`, so they make a free
  baseline to compare whisper against.
- **HiveMind clocks are accurate.** Caster "queen"/"egg" words cluster right after
  HiveMind queen deaths at an offset of -1 s (25 and 18 hits, against nulls of 12 and 4).
  Game windows need no offset search beyond a few seconds.
- **Aliases matter most.** `aliases.py` adds every name a linked HiveMind user has
  registered under (Von Ghoul is also "Dan", Corene is also "C-5") and the team sheet's
  spelling ("Keef"). The scorer drops name words that are common English (wordfreq) and
  skips "team <name>". On Spring Queening 2026 the most-mentioned player matched the known
  queen for 7 of 12 teams with aliases, against 4 of 12 without.
- **What still fails:**
  - queens too rarely named in the auto-captions; whisper with hotwords should help;
  - a loud drone outranks the queen (Alec 17 vs Jacobee 11);
  - draft teams, where pool-player attribution gets about 3 of 8 right.
- **Next signal to add.** Names said 0-5 s after their own side's queen dies are
  over-represented for known queens (lift 1.4-2.4, against about 0 for most drones), but
  counts were only 1-5 per player from the captions. It is worth combining with mention
  share once whisper transcripts are in. HiveMind events per game come from
  `kq_stream_highlights/hivemind_api.fetch_game_events` (66 games in 9 s).

## Checks and pass bar

- **Accuracy on the known queens** (849 and the known draft and FPKQL queens): the trial is
  worth scaling if high-confidence predictions are at least 90% right and cover most teams.
  If not, look at `all_mentions` for the misses. The likely causes:
  - nicknames the casters use that aren't the HiveMind name;
  - common-word names ("Cork", "Frank");
  - a team that changed queens partway through.
- **Offsets.** `video_offsets.json` should be small (tens of seconds) and similar across a
  cabinet's videos. A value at the ±180 s search edge means alignment failed. Cross-check
  one video against kq_stream_highlights' QR-code alignment (`video_align.py`), which also
  reads post-game QR codes to get exact offsets.
- **Human review before marking.** Only high-confidence guesses for teams with no known
  queen become 👑 edits, one commit per tournament like `5700f2b9`, and only after a person
  spot-checks a couple of games in the video.

## After the trial: what to run next

Run `python queen_inference/rank_tournaments.py --top 40` here; it takes about 2 minutes and
fetches any missing elimination-stage games. As of 2026-12-03 the top of the list is:

| Score | Tournament (id) | Teams | No known queen |
|---|---|---|---|
| 728 | Camp KQ 2023 (226) | 22 | 22 |
| 711 | Baltimore Brawl 5 (12) | 26 | 22, but the sheet marks 15 with 👑 |
| 678 | FPKQL Season 9 (317) | 12 | 12 |
| 664 | GDC VI (59) | 17 | 17, but the sheet has 34 👑 |
| 414 | West Circuit SF 2023 (106) | 12 | 12 |
| 318 | KQAF 5 (902) | 31 | 21 |
| 309 | Baltimore Brawl 6 (313) | 18 | 16 |

Older events (2022–2023) have almost no queen sign-ins, which makes them the biggest win. The
👑 marks already in their sheets (BB5, GDC VI, GDC VII and others) are extra ground truth;
`build_manifest.py` doesn't read them yet. Their matches mostly have no HiveMind stage type,
so pool and bracket games are mixed. Build a manifest with

```bash
python queen_inference/build_manifest.py --tournaments 226 12 317 59 --videos --out queen_inference/batch2_manifest.json
```

(where an empty `--videos` means every video of those tournaments), then rerun steps 2–6 with
`--manifest`.

Ranking caveat: `rank_tournaments.py` reads unstaged (pre-2023-style) matches from the cache
only. The cache now holds many of them, but not all; `--fetch-all` fetches the rest
(thousands of requests, an hour or more).
