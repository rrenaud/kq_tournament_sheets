"""Turn YouTube auto-captions (json3) into the transcript files score_queens.py reads, so
YouTube's own speech recognition can stand in for (or be compared with) whisper.

Fetch captions (no audio; one small request per video):
    yt-dlp --skip-download --write-auto-subs --sub-langs en-orig,en --sub-format json3 \
        -o '<captions>/%(id)s.%(ext)s' https://www.youtube.com/watch?v=<id>

    python queen_inference/captions_to_transcripts.py <captions dir> <work dir>
    python queen_inference/score_queens.py --work <work dir>

Writes <work>/transcripts/<id>.jsonl and .done (the .done records "source": "youtube-auto").
Prefers en-orig (the recogniser's own output) over en. json3 gives each word its start time;
a word's end is the next word's start.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def words_of(path: Path) -> list[tuple[float, str]]:
    out = []
    for ev in json.loads(path.read_text()).get("events", []):
        t0 = ev.get("tStartMs", 0)
        for seg in ev.get("segs") or []:
            w = seg.get("utf8", "").strip()
            if w:
                out.append(((t0 + seg.get("tOffsetMs", 0)) / 1000, w))
    return out


def main() -> None:
    captions, work = Path(sys.argv[1]), Path(sys.argv[2])
    (work / "transcripts").mkdir(parents=True, exist_ok=True)
    files = {}
    for p in sorted(captions.glob("*.json3")):
        vid, lang = p.name.split(".")[0], p.name.split(".")[1]
        if vid not in files or lang == "en-orig":
            files[vid] = p
    for vid, p in sorted(files.items()):
        words = words_of(p)
        with (work / "transcripts" / f"{vid}.jsonl").open("w") as f:
            for i in range(0, len(words), 12):  # ~sentence-sized lines
                chunk = words[i:i + 12]
                nxt = [t for t, _ in words[i + 1:i + 13]] + [chunk[-1][0] + 0.5]
                f.write(json.dumps({"start": chunk[0][0], "end": nxt[len(chunk) - 1],
                                    "text": " ".join(w for _, w in chunk),
                                    "words": [[t, e, w, 1.0] for (t, w), e in zip(chunk, nxt)]}) + "\n")
        (work / "transcripts" / f"{vid}.done").write_text(
            json.dumps({"source": "youtube-auto", "file": p.name, "words": len(words)}) + "\n")
        print(f"{vid}: {len(words)} words from {p.name}")


if __name__ == "__main__":
    main()
