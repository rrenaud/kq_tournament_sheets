"""Download each manifest video's audio and transcribe it with word timestamps (resumable).

    pip install -U yt-dlp faster-whisper rapidfuzz      # plus ffmpeg on PATH
    python queen_inference/transcribe.py --work /data/kq_audio
    python queen_inference/transcribe.py --work /data/kq_audio --only NFWoM2srwqk --model small

Per video, in --work:
    audio/<video_id>.m4a             bestaudio from YouTube (about 60 MB per hour)
    transcripts/<video_id>.jsonl     one line per segment: {start, end, text, words: [[start, end, word, p], ...]}
    transcripts/<video_id>.done      written last; a video with it is skipped on rerun

Whisper gets the names of the players of every team that plays on that video as hotwords,
so unusual nicknames come out spelled closer to the roster.
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def download(video: dict, audio_dir: Path, cookies_from_browser: str | None) -> Path:
    have = list(audio_dir.glob(f"{video['video_id']}.*"))
    have = [p for p in have if p.suffix not in (".part", ".ytdl")]
    if have:
        return have[0]
    cmd = ["yt-dlp", "-f", "bestaudio[ext=m4a]/bestaudio", "--no-playlist",
           "-o", str(audio_dir / "%(id)s.%(ext)s"), "--sleep-requests", "1", video["url"]]
    if cookies_from_browser:
        cmd[1:1] = ["--cookies-from-browser", cookies_from_browser]
    subprocess.run(cmd, check=True)
    return next(p for p in audio_dir.glob(f"{video['video_id']}.*") if p.suffix not in (".part", ".ytdl"))


def hotwords(manifest: dict, video: dict) -> str:
    names = []
    for g in video["games"]:
        teams = manifest["tournaments"][str(g["tournament_id"])]["teams"]
        for tid in (g["blue_team_id"], g["gold_team_id"]):
            names += [p["name"] for p in teams.get(str(tid), {}).get("players", [])]
    return ", ".join(dict.fromkeys(names))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(HERE / "trial_manifest.json"))
    ap.add_argument("--work", required=True, help="directory for audio and transcripts")
    ap.add_argument("--model", default="large-v3", help="large-v3 on >=10 GB GPU; medium or small otherwise")
    ap.add_argument("--compute-type", default="float16", help="int8_float16 / int8 for small GPUs or CPU")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--only", nargs="*", help="video ids to do (default: all in the manifest)")
    ap.add_argument("--jitter", type=float, default=10.0, help="max random seconds slept between downloads")
    ap.add_argument("--cookies-from-browser", help="e.g. firefox, if YouTube asks to sign in")
    ap.add_argument("--download-only", action="store_true")
    args = ap.parse_args()

    manifest = json.loads(Path(args.manifest).read_text())
    work = Path(args.work)
    (work / "audio").mkdir(parents=True, exist_ok=True)
    (work / "transcripts").mkdir(parents=True, exist_ok=True)
    todo = [v for v in manifest["videos"] if not args.only or v["video_id"] in args.only]

    # Download everything first (network bound), with jitter so YouTube sees a slow client.
    for i, v in enumerate(todo):
        if (work / "transcripts" / f"{v['video_id']}.done").exists():
            continue
        if not list((work / "audio").glob(f"{v['video_id']}.*")) and i:
            time.sleep(random.uniform(args.jitter / 2, args.jitter))
        try:
            download(v, work / "audio", args.cookies_from_browser)
        except subprocess.CalledProcessError as e:
            print(f"!! download failed for {v['video_id']}: {e}", file=sys.stderr)
    if args.download_only:
        return

    from faster_whisper import WhisperModel
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type)
    for v in todo:
        vid = v["video_id"]
        done = work / "transcripts" / f"{vid}.done"
        audio = [p for p in (work / "audio").glob(f"{vid}.*") if p.suffix not in (".part", ".ytdl")]
        if done.exists() or not audio:
            continue
        t0 = time.time()
        segments, info = model.transcribe(
            str(audio[0]), language="en", word_timestamps=True, vad_filter=True,
            hotwords=hotwords(manifest, v), condition_on_previous_text=False)
        out = work / "transcripts" / f"{vid}.jsonl"
        with out.open("w") as f:
            for s in segments:
                f.write(json.dumps({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                                    "words": [[round(w.start, 2), round(w.end, 2), w.word.strip(), round(w.probability, 3)]
                                              for w in (s.words or [])]}) + "\n")
        done.write_text(json.dumps({"model": args.model, "seconds": round(time.time() - t0),
                                    "audio_seconds": round(info.duration)}) + "\n")
        print(f"{vid}: {info.duration / 3600:.1f} h audio in {(time.time() - t0) / 60:.0f} min", flush=True)


if __name__ == "__main__":
    main()
