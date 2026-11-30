"""Read-once, rate-limited cache for KQ web sources (HiveMind API, Challonge).

Follows the layout of kq_stream_highlights/hivemind_scraper.py:
cache/<source>/<category>/<key>.json holds the parsed response exactly as the
scraper there writes it, so either project can read the other's cache.

Every network read goes through `get`, which
- returns the cached file when one exists (unless `force`),
- waits so each host gets at most one request per MIN_INTERVAL seconds,
- caches failures too (as {"_error": ..., "_status": ...}), so a dead link is
  not asked for again,
- appends {path, url, fetched_at, status} to cache/index.jsonl, which records
  when each file was fetched. Files seeded from another cache get that cache's
  date (see `seed_from`).
"""

from __future__ import annotations

import json
import shutil
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "cache"
INDEX = CACHE / "index.jsonl"
UA = "Mozilla/5.0 (kq-archive-script)"
MIN_INTERVAL = {"kqhivemind.com": 0.5, "challonge.com": 3.0}
DEFAULT_INTERVAL = 2.0

_last_request: dict[str, float] = {}
_index: dict[str, dict] | None = None


def _host_key(url: str) -> str:
    host = urlparse(url).hostname or ""
    for h in MIN_INTERVAL:
        if host == h or host.endswith("." + h):
            return h
    return host


def _throttle(url: str) -> None:
    host = _host_key(url)
    wait = MIN_INTERVAL.get(host, DEFAULT_INTERVAL) - (time.monotonic() - _last_request.get(host, -1e9))
    if wait > 0:
        time.sleep(wait)
    _last_request[host] = time.monotonic()


def index() -> dict[str, dict]:
    """path (relative to cache/) -> latest index record."""
    global _index
    if _index is None:
        _index = {}
        if INDEX.exists():
            for line in INDEX.read_text().splitlines():
                if line.strip():
                    rec = json.loads(line)
                    _index[rec["path"]] = rec
    return _index


def _record(path: Path, url: str, status: int | str, fetched_at: str | None = None) -> None:
    rec = {"path": str(path.relative_to(CACHE)), "url": url, "status": status,
           "fetched_at": fetched_at or datetime.now(timezone.utc).isoformat(timespec="seconds")}
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    with open(INDEX, "a") as f:
        f.write(json.dumps(rec) + "\n")
    index()[rec["path"]] = rec


def fetched_at(path: Path) -> datetime | None:
    rec = index().get(str(path.relative_to(CACHE)))
    return datetime.fromisoformat(rec["fetched_at"]) if rec else None


def read_url(url: str, accept: str = "application/json") -> bytes:
    """One throttled GET. Raises urllib.error.HTTPError / URLError."""
    _throttle(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def get(path: Path, url: str, fetch: Callable[[], Any], force: bool = False) -> Any:
    """Cached value at `path`, else `fetch()` (which does the network reads) saved there.

    Returns None for a cached or fresh failure.
    """
    if path.exists() and not force:
        data = json.loads(path.read_text())
        return None if isinstance(data, dict) and "_error" in data else data
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = fetch()
        status: int | str = 200
    except urllib.error.HTTPError as e:
        data, status = {"_error": str(e), "_status": e.code}, e.code
    except (urllib.error.URLError, ValueError, TimeoutError) as e:
        # network trouble is not cached: it may work next time
        print(f"  not cached, will retry later: {url}: {e}")
        return None
    path.write_text(json.dumps(data, indent=2))
    _record(path, url, status)
    return None if status != 200 else data


def seed_from(src: Path, dst: Path, fetched: str) -> int:
    """Copy another project's cache files we don't have yet, recording `fetched` as their date."""
    n = 0
    for f in src.rglob("*.json"):
        target = dst / f.relative_to(src)
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target)
        _record(target, f"seeded from {src.parent.parent.name}/{src.parent.name}/{src.name}", 200, fetched)
        n += 1
    return n
