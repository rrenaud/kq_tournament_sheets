# Trial transcription (2026-12-03)

- **Model:** faster-whisper large-v3, float16, on an RTX 4090. Settings: word timestamps,
  VAD filter, roster names as hotwords, audio fed in 30-minute chunks (whole multi-hour files
  used over 20 GB of host RAM).
- **Speed:** 41.6 h of audio in 72 min of GPU time, about 35x realtime, or 1.7 GPU-minutes
  per hour of audio.
- **No casting:** the two FPKQL S13 streams (qCh_f6vOY_o, v_vtE7IIqjc) have a digitally
  silent audio track (-91 dB), so their transcripts are empty.
- **Mention-count scorer** (`score_queens.py`, before the aliases commit), on known queens:
  high confidence 7/9 right, low confidence 4/11. Offsets of -125 s (NRPAxJj0STM) and
  -90 s (kdWN_XkPcNI) look wrong; HiveMind clocks are otherwise within a few seconds.

## Whisper vs YouTube auto-captions

On the 7 trial videos that have both, Haiku role extraction is at least as good on
YouTube captions as on whisper. Both pick 16 of 16 high-confidence known queens right,
captions cover about 8 points more players, and the two sources agree on 34 of 40 teams.
Captions keep about 30% more words, while whisper spells rare names better (Jacobee 18 vs 0),
so plain mention counting does better on whisper (9/10 vs 6/10 high confidence). Plan:
captions first, whisper only for videos without captions that pass a sound check
(`whisper_backfill.py`).

Files: `whisper_transcripts/<video>.jsonl.gz` (segments with word timings, as written by
`transcribe.py`) and `.done.json` (model, seconds, audio seconds); `queen_predictions.csv`
and `video_offsets.json` from `score_queens.py`.
