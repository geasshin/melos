"""Lyrics on demand from LRCLIB, cached under `<data_dir>/lyrics/<track_id>.json`.

A track's lyrics are fetched the first time somebody asks for them, then served from the
local cache. A miss is remembered for seven days (negative cache), so a track LRCLIB does
not know is not asked again on every play. The audio file is never read, moved or written.

- `fetch(app, track, client=None, now=None)` returns a state dict and never raises for
  network problems. `client` is an HTTP client exposing `get_json(path, params) ->
  (status, payload)`; tests inject a fake one, while the real app uses the shared
  `LrclibClient`.
- `best_match(rows, track)` picks the closest record: title and artist close, duration
  within ±5 s, synchronized lyrics preferred over plain ones.
- `parse_lrc(text)` returns `[{"time": seconds, "text": line}]` and tolerates malformed
  input instead of raising.

States:
    found        {synced, plain, instrumental, source}   cached forever
    missing      {expires_at}                             cached for seven days
    unavailable  {reason: offline|rate_limited|network}   never cached

Search index (schema 12): a found entry is written to `lyrics_fts` under a short
connection, `track_id` plus the raw text (synced lines joined, else plain). Deleting a
track drops its row through the `lyrics_fts_delete` trigger. `backfill_index(app)` indexes
the cache files written before the index existed, in one bounded pass at startup.

Polite sweep: `sweep(app, after_id)` fetches the lyrics of liked tracks that have none
cached yet, one track per wake-up (the scheduler calls it every minute), only while the
network is on, and walks the library by id so every liked track gets its turn. The
seven-day negative cache is the brake: a track LRCLIB does not know is not asked again
before it expires.

`search(app, query)` returns `[{"track": Track, "line": ..., "parts": [{text, match}]}]` for
liked tracks whose indexed lyrics contain every word of the query, accents and case ignored.
The line is the first one holding all the words; `parts` cuts it so the screen can set the
searched words apart (joined, the pieces give the line back).
"""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, models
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

# Recherche par paroles et balayage poli (schéma 12).
SEARCH_MIN_CHARS = 3
SEARCH_LIMIT = 30
SWEEP_PER_TICK = 1
SWEEP_SCAN = 50
BACKFILL_LIMIT = 500

_TIMESTAMP_RE = re.compile(r"\[(\d{1,3}):([0-5]?\d)(?:[.:](\d{1,3}))?\]")
_WORD_TIMESTAMP_RE = re.compile(r"<\d{1,3}:[0-5]?\d(?:[.:]\d{1,3})?>")
_OFFSET_RE = re.compile(r"^\[offset:\s*([+-]?\d+)\s*\]$", re.IGNORECASE)
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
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
        index_entry(app, track_id, entry)
        return {**entry, "cached": False}


# ---------------------------------------------------------------- search index

def _index_text(entry: dict) -> str:
    """The raw text of a found entry: synced lines, one per line, else the plain lyrics."""
    lines = [_text(line.get("text")) for line in entry.get("synced") or [] if isinstance(line, dict)]
    text = "\n".join(line for line in lines if line)
    if text:
        return text
    plain = entry.get("plain")
    return plain.strip() if isinstance(plain, str) else ""


def index_entry(app, track_id: int, entry: dict) -> bool:
    """Write (or replace) one track's row in `lyrics_fts`. Never raises.

    Only a track still present in `tracks` gets a row: the search joins the two tables, so an
    orphan would never surface and would linger forever.
    """
    if not isinstance(entry, dict) or entry.get("status") != "found":
        return False
    try:
        track_id = int(track_id)
    except (TypeError, ValueError):
        return False
    text = _index_text(entry)
    if not text:
        return False
    try:
        with app.db() as conn:
            if conn.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone() is None:
                return False
            conn.execute("DELETE FROM lyrics_fts WHERE track_id = ?", (track_id,))
            conn.execute("INSERT INTO lyrics_fts (track_id, text) VALUES (?, ?)", (track_id, text))
        return True
    except Exception as exc:  # noqa: BLE001 - an index problem must never break a lyrics request
        log.info("lyrics index write failed: %s", exc)
        return False


def backfill_index(app, limit: int = BACKFILL_LIMIT, after: str = "") -> dict:
    """Index the cached lyrics written before schema 12, in bounded passes.

    Reads at most `limit` cache files starting after the `after` file name and returns
    `{"indexed": n, "cursor": next_file, "done": bool}`. The caller stores the cursor and
    calls again at the next wake-up, so a large cache folder is caught up without ever
    holding the scheduler for long.
    """
    folder = Path(app.config.data_dir) / "lyrics"
    try:
        paths = [path for path in sorted(folder.glob("*.json")) if path.name > after]
    except OSError:
        return {"indexed": 0, "cursor": "", "done": True}
    batch = paths[:max(0, int(limit))]
    now = time.time()
    indexed = 0
    for path in batch:
        try:
            track_id = int(path.stem)
        except ValueError:
            continue
        entry = _read_cache(path, now)
        if entry is not None and entry.get("status") == "found" and index_entry(app, track_id, entry):
            indexed += 1
    done = len(paths) <= len(batch)
    return {"indexed": indexed, "cursor": "" if done else batch[-1].name, "done": done}


_SWEEP_QUERY = """
SELECT t.id, t.title, t.artist_credit, ar.name AS artist, al.title AS album, t.duration
FROM tracks t JOIN artists ar ON ar.id = t.artist_id
LEFT JOIN albums al ON al.id = t.album_id
WHERE t.liked = 1 AND t.id > ? ORDER BY t.id LIMIT ?
"""


def _sweep_rows(app, after_id: int) -> list:
    with app.db() as conn:
        return conn.execute(_SWEEP_QUERY, (int(after_id), SWEEP_SCAN)).fetchall()


def sweep(app, after_id: int = 0, limit: int = SWEEP_PER_TICK, client=None,
          now: float | None = None) -> dict:
    """Fetch the lyrics of liked tracks that have no usable cache yet.

    One track per wake-up by default (`limit`), never on a dead network, and never twice in
    a row: the walk goes by id from `after_id` and the caller stores the returned `cursor`.
    A found or still-valid negative cache costs nothing. Returns
    `{"fetched": n, "cursor": next_id}`; a cursor of 0 means the walk reached the end.
    """
    result = {"fetched": 0, "cursor": max(0, int(after_id or 0))}
    if not getattr(app.config, "network", True):
        return result
    when = time.time() if now is None else float(now)
    rows = _sweep_rows(app, result["cursor"])
    if not rows and result["cursor"]:
        result["cursor"] = 0
        rows = _sweep_rows(app, 0)
    for row in rows:
        track = dict(row)
        result["cursor"] = int(track["id"])
        if _read_cache(cache_path(app, track["id"]), when) is not None:
            continue
        fetch(app, track, client=client, now=when)
        result["fetched"] += 1
        if result["fetched"] >= max(1, int(limit)):
            break
    if len(rows) < SWEEP_SCAN:
        result["cursor"] = 0
    return result


# ---------------------------------------------------------------- search

def _terms(query: str) -> list[str]:
    return [word for word in _WORD_RE.findall(query or "") if word]


def _match_expression(terms: list[str]) -> str:
    """FTS5 query: every word, quoted so punctuation cannot be read as syntax."""
    return " AND ".join('"' + term.replace('"', "") + '"' for term in terms)


def _best_line(text: str, terms: list[str]) -> str:
    """First line holding every word, accents and case ignored; else the first close one."""
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return ""
    wanted = [word for word in (name_key(term) for term in terms) if word]
    keys = [set(name_key(line).split()) for line in lines]
    if wanted:
        for line, words in zip(lines, keys):
            if all(word in words for word in wanted):
                return line
        for line, words in zip(lines, keys):
            if any(word in words for word in wanted):
                return line
    return lines[0]


def _line_parts(line: str, terms: list[str]) -> list[dict]:
    """The line cut into `{text, match}` pieces that join back to it exactly.

    A word matches when it equals a word of the query, accents and case ignored (the
    rule of the index). Neighbouring matched words form one piece with what separates
    them, so a phrase reads as one highlight. Pieces rather than offsets: Python counts
    code points and JavaScript UTF-16 units, and an emoji in a line would shift every mark.
    """
    wanted = {key for key in (name_key(term) for term in terms) if key}
    parts: list[dict] = []
    pos = 0
    previous_hit = False
    for match in _WORD_RE.finditer(line):
        hit = name_key(match.group()) in wanted
        if not hit:
            previous_hit = False
            continue
        if previous_hit and parts and parts[-1]["match"]:
            parts[-1]["text"] += line[pos:match.end()]
        else:
            if match.start() > pos:
                parts.append({"text": line[pos:match.start()], "match": False})
            parts.append({"text": match.group(), "match": True})
        pos = match.end()
        previous_hit = True
    if pos < len(line):
        parts.append({"text": line[pos:], "match": False})
    return parts


def search(app, query: str, limit: int = SEARCH_LIMIT) -> list[dict]:
    """Liked tracks whose indexed lyrics contain every word of `query`, kept to `limit`."""
    query = (query or "").strip()
    if len(query) < SEARCH_MIN_CHARS:
        return []
    terms = _terms(query)
    if not terms:
        return []
    try:
        with app.db() as conn:
            rows = conn.execute(
                "SELECT lyrics_fts.track_id AS track_id, lyrics_fts.text AS text "
                "FROM lyrics_fts JOIN tracks t ON t.id = lyrics_fts.track_id "
                "WHERE lyrics_fts MATCH ? AND t.liked = 1 "
                "ORDER BY bm25(lyrics_fts), t.id LIMIT ?",
                (_match_expression(terms), min(SEARCH_LIMIT, max(1, int(limit))))).fetchall()
            tracks = models.get_tracks(conn, [row["track_id"] for row in rows], app.music_dir())
    except sqlite3.OperationalError as exc:
        log.info("lyrics search failed: %s", exc)
        return []
    by_id = {track["id"]: track for track in tracks}
    items = []
    for row in rows:
        if row["track_id"] not in by_id:
            continue
        line = _best_line(row["text"], terms)
        items.append({"track": by_id[row["track_id"]], "line": line, "parts": _line_parts(line, terms)})
    return items
