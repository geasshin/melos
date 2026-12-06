"""Lyrics on demand from LRCLIB, cached under `<data_dir>/lyrics/<track_id>.json`.

No library sweep: a track's lyrics are fetched the first time the client asks for
them, then served from the local cache. A miss is remembered for seven days
(negative cache), so a track LRCLIB does not know is not asked again on every
play. The audio file is never read, moved or written.

- `fetch(app, track, client=None, now=None)` returns a state dict and never
  raises for network problems. `client` is an HTTP client exposing
  `get_json(path, params) -> (status, payload)`; tests inject a fake one, while
  the real app uses the shared `LrclibClient`.
- `best_match(rows, track)` picks the closest record: title and artist close,
  duration within ±5 s, synchronized lyrics preferred over plain ones.
- `parse_lrc(text)` returns `[{"time": seconds, "text": line}]` and tolerates
  malformed input instead of raising.

States:
    found        {synced, plain, instrumental, source}   cached forever
    missing      {expires_at}                             cached for seven days
    unavailable  {reason: offline|rate_limited|network}   never cached
"""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .models import UNKNOWN_ARTIST, name_key

log = logging.getLogger("melos.lyrics")

BASE = "https://lrclib.net"
USER_AGENT = f"Melos/{__version__} (https://github.com/geasshin/melos)"
TIMEOUT = 6.0
DURATION_TOLERANCE = 5.0
NEGATIVE_TTL = 7 * 24 * 3600.0
CACHE_VERSION = 1
# Anonymous clients get roughly 45 requests per minute. Stay below that and
# refuse locally instead of waiting: a lyrics panel should never block for a minute.
RATE_LIMIT = 40
RATE_WINDOW = 60.0
MIN_TITLE_SCORE = 0.7
MIN_ARTIST_SCORE = 0.4

_TIMESTAMP_RE = re.compile(r"\[(\d{1,3}):([0-5]?\d)(?:[.:](\d{1,3}))?\]")
_WORD_TIMESTAMP_RE = re.compile(r"<\d{1,3}:[0-5]?\d(?:[.:]\d{1,3})?>")
_OFFSET_RE = re.compile(r"^\[offset:\s*([+-]?\d+)\s*\]$", re.IGNORECASE)
_ARTIST_SPLIT_RE = re.compile(r"\s*(?:,|;|/|&|\band\b|\bfeat\.?\b|\bft\.?\b|\bfeaturing\b)\s*",
                              re.IGNORECASE)

_client_lock = threading.Lock()
_default_client: LrclibClient | None = None
_locks_guard = threading.Lock()
_track_locks: dict[int, threading.Lock] = {}


class LrclibClient:
    """Minimal LRCLIB client. `get_json` is the only method that touches the network."""

    def __init__(self, user_agent: str = USER_AGENT, timeout: float = TIMEOUT):
        self.user_agent = user_agent
        self.timeout = timeout
        self._limit_lock = threading.Lock()
        self._stamps: deque[float] = deque()

    def _allow(self) -> bool:
        """Sliding window on request starts. Refuse instead of sleeping."""
        now = time.monotonic()
        with self._limit_lock:
            while self._stamps and now - self._stamps[0] >= RATE_WINDOW:
                self._stamps.popleft()
            if len(self._stamps) >= RATE_LIMIT:
                return False
            self._stamps.append(now)
            return True

    def get_json(self, path: str, params: dict | None = None) -> tuple[int, object]:
        """One GET against lrclib.net. Returns (status, payload); status 0 on failure."""
        if not self._allow():
            log.info("lrclib: local rate limit reached, request skipped")
            return 429, None
        url = BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(
            url, headers={"User-Agent": self.user_agent, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
                status = int(getattr(response, "status", 200))
        except urllib.error.HTTPError as exc:
            return int(exc.code), None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log.info("lrclib request failed %s: %s", path, exc)
            return 0, None
        try:
            return status, json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            log.info("lrclib response is not JSON %s: %s", path, exc)
            return 0, None


def default_client() -> LrclibClient:
    global _default_client
    with _client_lock:
        if _default_client is None:
            _default_client = LrclibClient()
        return _default_client


def _lock_for(track_id: int) -> threading.Lock:
    with _locks_guard:
        lock = _track_locks.get(track_id)
        if lock is None:
            lock = _track_locks[track_id] = threading.Lock()
        return lock


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _number(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _integer(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _iso(when: float) -> str:
    return datetime.fromtimestamp(when, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cache_path(app, track_id: int) -> Path:
    return Path(app.config.data_dir) / "lyrics" / f"{int(track_id)}.json"


# ---------------------------------------------------------------- LRC parsing

def parse_lrc(text) -> list[dict]:
    """Parse LRC into sorted `{"time", "text"}` lines. Never raises on bad input.

    Handles several timestamps per line, `[offset:ms]`, enhanced word timings,
    BOM and CRLF. Metadata tags and lines without a valid timestamp are skipped.
    """
    if not isinstance(text, str) or not text.strip():
        return []
    offset = 0.0
    found: list[tuple[float, int, str]] = []
    for order, raw in enumerate(text.replace("\ufeff", "").splitlines()):
        line = raw.strip()
        if not line:
            continue
        offset_match = _OFFSET_RE.match(line)
        if offset_match:
            try:
                offset = int(offset_match.group(1)) / 1000.0
            except ValueError:
                pass
            continue
        stamps = list(_TIMESTAMP_RE.finditer(line))
        if not stamps:
            continue
        body = _WORD_TIMESTAMP_RE.sub("", _TIMESTAMP_RE.sub("", line)).strip()
        if not body:
            continue
        for stamp in stamps:
            minutes, seconds, fraction = stamp.groups()
            try:
                when = int(minutes) * 60 + int(seconds)
            except ValueError:
                continue
            if fraction:
                when += int(fraction.ljust(3, "0")[:3]) / 1000.0
            found.append((round(max(0.0, when + offset), 3), order, body))
    found.sort(key=lambda item: (item[0], item[1]))
    lines: list[dict] = []
    seen: set[tuple[float, str]] = set()
    for when, _order, body in found:
        key = (when, body)
        if key in seen:
            continue
        seen.add(key)
        lines.append({"time": when, "text": body})
    return lines


# ---------------------------------------------------------------- matching

def _artist_keys(text) -> set[str]:
    value = _text(text)
    if not value:
        return set()
    return {key for key in (name_key(part) for part in _ARTIST_SPLIT_RE.split(value)) if key}


def _title_score(want, got) -> float:
    a, b = name_key(_text(want)), name_key(_text(got))
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.85
    return difflib.SequenceMatcher(None, a, b).ratio()


def _artist_score(want, got) -> float:
    wanted = _text(want)
    if not wanted or name_key(wanted) == name_key(UNKNOWN_ARTIST):
        return 1.0  # No usable artist on our side: stay neutral.
    a, b = _artist_keys(wanted), _artist_keys(got)
    if not b:
        return 0.0
    if a & b:
        return 1.0
    return max((difflib.SequenceMatcher(None, x, y).ratio() for x in a for y in b), default=0.0)


def _duration_score(want: float | None, got: float | None) -> tuple[float | None, float | None]:
    """(score, difference). score None means 'outside the ±5 s window, reject'."""
    if want is None or got is None:
        return 0.5, None
    diff = abs(want - got)
    if diff > DURATION_TOLERANCE:
        return None, diff
    return 1.0 - diff / (DURATION_TOLERANCE * 2), diff


def best_match(rows, track) -> dict | None:
    """Closest LRCLIB record for this track, or None when nothing is plausible."""
    want_title = track.get("title") if isinstance(track, dict) else None
    want_artist = (track.get("artist_credit") or track.get("artist")) if isinstance(track, dict) else None
    want_duration = _number(track.get("duration")) if isinstance(track, dict) else None
    best: dict | None = None
    best_key: tuple | None = None
    for row in rows or []:
        if not isinstance(row, dict) or row.get("instrumental"):
            continue
        synced = _text(row.get("syncedLyrics"))
        plain = _text(row.get("plainLyrics"))
        if not synced and not plain:
            continue
        title_score = _title_score(want_title, row.get("trackName") or row.get("name"))
        if title_score < MIN_TITLE_SCORE:
            continue
        artist_score = _artist_score(want_artist, row.get("artistName"))
        if artist_score < MIN_ARTIST_SCORE:
            continue
        duration_score, diff = _duration_score(want_duration, _number(row.get("duration")))
        if duration_score is None:
            continue
        score = 50 * title_score + 35 * artist_score + 15 * duration_score + (10 if synced else 0)
        key = (-score, diff if diff is not None else 1e9, 0 if synced else 1,
               _integer(row.get("id")) or 0)
        if best_key is None or key < best_key:
            best, best_key = row, key
    return best


# ---------------------------------------------------------------- cache

def _read_cache(path: Path, now: float) -> dict | None:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
        return None
    status = data.get("status")
    if status == "found":
        return data if isinstance(data.get("synced"), list) else None
    if status == "missing":
        try:
            expires = float(data.get("expires_at"))
        except (TypeError, ValueError):
            return None
        return data if expires > now else None
    return None


def _write_cache(path: Path, entry: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(entry, handle, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as exc:
        log.info("lyrics cache write failed: %s", exc)


# ---------------------------------------------------------------- fetch

def _search(client, track) -> tuple[bool, list[dict], str]:
    """(ok, rows, reason). A rejected query is retried once without `duration`."""
    title = _text(track.get("title"))
    if not title:
        return True, [], "empty"
    params: dict[str, object] = {"track_name": title}
    artist = _text(track.get("artist")) or _text(track.get("artist_credit"))
    if artist:
        params["artist_name"] = artist
    album = _text(track.get("album"))
    if album:
        params["album_name"] = album
    duration = _number(track.get("duration"))
    if duration:
        params["duration"] = int(round(duration))
    try:
        status, payload = client.get_json("/api/search", params)
        status = _integer(status) or 0
        if status == 400 and "duration" in params:
            params.pop("duration")
            status, payload = client.get_json("/api/search", params)
            status = _integer(status) or 0
    except Exception as exc:  # a fake or real client must never break a request
        log.info("lrclib search failed: %s", exc)
        return False, [], "network"
    if status == 429:
        return False, [], "rate_limited"
    if status != 200 or not isinstance(payload, list):
        return False, [], "network"
    return True, [row for row in payload if isinstance(row, dict)], ""


def _found_entry(track_id: int, row: dict, when: float) -> dict:
    synced_raw = row.get("syncedLyrics")
    plain_raw = row.get("plainLyrics")
    return {
        "version": CACHE_VERSION,
        "track_id": track_id,
        "status": "found",
        "fetched_at": _iso(when),
        "instrumental": False,
        "source": {
            "id": _integer(row.get("id")),
            "title": row.get("trackName") or row.get("name"),
            "artist": row.get("artistName"),
            "album": row.get("albumName"),
            "duration": _number(row.get("duration")),
        },
        "synced": parse_lrc(synced_raw) if isinstance(synced_raw, str) else [],
        "plain": plain_raw if isinstance(plain_raw, str) and plain_raw.strip() else None,
    }


def _unavailable(track_id: int, reason: str) -> dict:
    return {"version": CACHE_VERSION, "track_id": track_id, "status": "unavailable", "reason": reason}


def fetch(app, track: dict, client=None, now: float | None = None) -> dict:
    """Lyrics state for one track: cache first, LRCLIB once, negative cache on a miss.

    The audio file is never opened. Network failures return `status='unavailable'`
    and are not cached, so the next request can try again.
    """
    if not isinstance(track, dict):
        return {"version": CACHE_VERSION, "track_id": None, "status": "missing", "reason": "no_track"}
    track_id = _integer(track.get("id"))
    if not track_id:
        return {"version": CACHE_VERSION, "track_id": None, "status": "missing", "reason": "no_track"}
    when = time.time() if now is None else float(now)
    path = cache_path(app, track_id)
    cached = _read_cache(path, when)
    if cached is not None:
        return {**cached, "cached": True}
    if client is None:
        if not getattr(app.config, "network", True):
            return _unavailable(track_id, "offline")
        client = default_client()
    with _lock_for(track_id):
        cached = _read_cache(path, when)  # another thread may have filled it meanwhile
        if cached is not None:
            return {**cached, "cached": True}
        ok, rows, reason = _search(client, track)
        if not ok:
            return _unavailable(track_id, reason)
        match = best_match(rows, track)
        if match is None:
            entry = {
                "version": CACHE_VERSION,
                "track_id": track_id,
                "status": "missing",
                "fetched_at": _iso(when),
                "expires_at": when + NEGATIVE_TTL,
            }
            _write_cache(path, entry)
            return {**entry, "cached": False}
        entry = _found_entry(track_id, match, when)
        _write_cache(path, entry)
        return {**entry, "cached": False}
