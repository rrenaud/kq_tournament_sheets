"""Slowly download YouTube auto-captions (json3, word-timed) for every HiveMind tournament video.

    python queen_inference/fetch_captions.py                      # every HiveMind tournament video
    python queen_inference/fetch_captions.py --min-delay 30 --max-delay 60

Writes cache/youtube_captions/<video_id>.<lang>.json3.gz (this repo) and appends one JSON
line per attempt to status.jsonl there ({video_id, status: ok|none|error, lang, at, detail}).
That folder is the cache: a video with a caption file, or an ok/none status, is never asked
for again, so it can be stopped and restarted any time. Progress goes to fetch.log there
(not committed).
On signs of rate limiting (HTTP 429, "confirm you're not a bot") it backs off 15, 30, 60
minutes and gives up after 3 strikes in a row.

Captions -> transcripts the scorer reads: gunzip into a folder, then captions_to_transcripts.py.
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from build_manifest import VIDEOS, yt_id

DEFAULT_OUT = Path(__file__).resolve().parents[1] / "cache" / "youtube_captions"
BLOCKED = ("HTTP Error 429", "Too Many Requests", "confirm you", "not a bot", "Sign in to confirm")


def done_ids(status: Path) -> set[str]:
    """Videos not to fetch again: a caption file is cached, or YouTube said it has none."""
    out = {p.name.split(".")[0] for p in status.parent.glob("*.json3.gz")}
    if status.exists():
        for line in status.open():
            r = json.loads(line)
            if r["status"] in ("ok", "none"):
                out.add(r["video_id"])
    return out


def fetch(vid: str, lang: str, tmp: Path) -> tuple[Path | None, str]:
    r = subprocess.run(
        ["yt-dlp", "--no-update", "--skip-download", "--write-auto-subs", "--sub-langs", lang,
         "--sub-format", "json3", "--sleep-requests", "2", "-o", str(tmp / "%(id)s.%(ext)s"),
         f"https://www.youtube.com/watch?v={vid}"],
        capture_output=True, text=True, timeout=600)
    got = next(tmp.glob(f"{vid}.*json3"), None)
    err = "\n".join(l for l in r.stderr.splitlines() if l.startswith("ERROR"))
    return got, err


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--min-delay", type=float, default=20)
    ap.add_argument("--max-delay", type=float, default=40)
    ap.add_argument("--seed-from", type=Path, help="folder of already-downloaded <id>.<lang>.json3 to import")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    status = args.out / "status.jsonl"

    def log(vid: str, st: str, lang: str = "", detail: str = "") -> None:
        with status.open("a") as f:
            f.write(json.dumps({"video_id": vid, "status": st, "lang": lang, "detail": detail[:300],
                                "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")

    if args.seed_from:
        have = done_ids(status)
        for p in sorted(args.seed_from.glob("*.en-orig.json3")):
            vid = p.name.split(".")[0]
            if vid not in have:
                with p.open("rb") as src, gzip.open(args.out / f"{p.name}.gz", "wb") as dst:
                    shutil.copyfileobj(src, dst)
                log(vid, "ok", "en-orig", f"seeded from {args.seed_from}")

    ids = list(dict.fromkeys(yt_id(json.loads(l)["video_id"]) for l in VIDEOS.open()
                             if json.loads(l)["service"] == "youtube"))
    todo = [v for v in ids if v not in done_ids(status)]
    print(f"{len(ids)} videos, {len(todo)} to do -> {args.out}", flush=True)
    strikes, n_ok = 0, 0
    for i, vid in enumerate(todo, 1):
        if i > 1:
            time.sleep(random.uniform(args.min_delay, args.max_delay))
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            got, err = fetch(vid, "en-orig", tmp)
            lang = "en-orig"
            if not got and not any(b in err for b in BLOCKED):
                got, err2 = fetch(vid, "en", tmp)
                lang, err = "en", err2 or err
            if got:
                with got.open("rb") as src, gzip.open(args.out / f"{vid}.{lang}.json3.gz", "wb") as dst:
                    shutil.copyfileobj(src, dst)
                log(vid, "ok", lang)
                n_ok, strikes = n_ok + 1, 0
            elif any(b in err for b in BLOCKED):
                strikes += 1
                log(vid, "error", detail=err)
                if strikes >= 3:
                    print(f"blocked 3 times in a row; stopping at {i}/{len(todo)}", flush=True)
                    break
                wait = 15 * 60 * 2 ** (strikes - 1)
                print(f"rate limited ({err[:120]}); sleeping {wait // 60} min", flush=True)
                time.sleep(wait)
            elif err:
                log(vid, "error", detail=err)  # e.g. private/removed video; retried on rerun
            else:
                log(vid, "none")  # video exists but has no auto-captions
        if i % 10 == 0 or i == len(todo):
            print(f"{i}/{len(todo)} done, {n_ok} with captions this run", flush=True)


if __name__ == "__main__":
    main()
