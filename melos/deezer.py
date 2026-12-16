"""Deezer public API client (no key). OWNER: lot « recherche ».

Used for reference durations (search scoring), ISRC lookups, artist discographies,
related artists (mixes) and new releases (radar). Contract:

- `DeezerClient(cache_dir: Path, enabled: bool)`.
- Rate limit: at most 50 requests per 5 seconds, shared by all threads (sliding window + lock).
- Cache: JSON responses cached in memory and on disk under `cache_dir` with a TTL
  (search 1 h, artist albums 6 h, artist top 7 days, album tracks 7 days, related 7 days).
- Network failure, timeout (4 s), HTTP error or a Deezer `{"error": ...}` payload:
  log at INFO and return `[]` or `None`. Never raise to the caller.
- `enabled=False` (tests, --offline): every method returns `[]` or `None` without I/O.
- Quota error (code 4): wait 5 s and retry exactly once.

`_get_json(path, params)` is the only method that touches the network, so tests replace it.

Normalized shapes (plain dicts, all keys present, None when unknown):
    Track  {id, title, artist, artist_id, album, album_id, duration (int s), isrc, track_position,
            disk_number, cover (url), release_date}
    Artist {id, name, picture (url), nb_fan}
    Album  {id, title, artist, artist_id, release_date ('YYYY-MM-DD'), record_type ('album'|'single'|'ep'|'compile'),
            cover (url, big), nb_tracks}
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path

from .models import name_key

log = logging.getLogger("melos.deezer")

TIMEOUT = 4.0
USER_AGENT = "Melos"
RATE_LIMIT = 50
RATE_WINDOW = 5.0
QUOTA_WAIT = 5.0

SEARCH_TTL = 3600.0
# Réponses gardées en mémoire au plus ; le disque garde le reste jusqu’à expiration (cache_prune).
MEMORY_CACHE_MAX = 2000
ARTIST_TTL = 6 * 3600.0
ALBUMS_TTL = 6 * 3600.0
ALBUM_TTL = 7 * 24 * 3600.0
TRACK_TTL = 7 * 24 * 3600.0
TOP_TTL = 7 * 24 * 3600.0
RELATED_TTL = 7 * 24 * 3600.0

# Discographie : la pagination Deezer s'arrête au bout de ces bornes, jamais avant l'épuisement.
ALBUMS_MAX_PAGES = 10
ALBUMS_MAX_ALBUMS = 1000

_MISS = object()


def _next_index(url: object, fallback: int) -> int:
    """L'`index` d'un lien `next` Deezer, sinon la position de repli."""
    try:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(str(url)).query)
        value = query.get("index")
        if value:
            return max(0, int(value[0]))
    except (TypeError, ValueError):
        pass
    return max(0, int(fallback))


def _int_or_none(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _cover(*candidates) -> str | None:
    for value in candidates:
        if value:
            return str(value)
    return None


def _position(value) -> int:
    """Disc or track position as a sortable int; unknown, zero or negative positions count as 0."""
    number = _int_or_none(value)
    return number if number is not None and number > 0 else 0


def track_order_key(track: dict, index: int = 0) -> tuple:
    """Sort key of the album view (disc, track, title key, id), so a queue built from Deezer
    comes out in the same order as `album_detail`. `index` keeps the sort stable and covers
    tracks that share every other field."""
    return (_position(track.get("disk_number")), _position(track.get("track_position")),
            name_key(track.get("title")), _int_or_none(track.get("id")) or 0, index)


def sort_tracks(tracks) -> list[dict]:
    """Tracks in tracklist order, silently dropping entries that are not objects.

    Albums whose tracks carry no position fall back to the title key then the Deezer id,
    the very fallback the album view applies when `track_no` is NULL: the queue order and
    the album page stay identical, and odd payloads never raise."""
    if not isinstance(tracks, list):
        return []
    rows = [(index, track) for index, track in enumerate(tracks) if isinstance(track, dict)]
    rows.sort(key=lambda row: track_order_key(row[1], row[0]))
    return [track for _, track in rows]


class DeezerClient:
    BASE = "https://api.deezer.com"

    def __init__(self, cache_dir: Path, enabled: bool = True):
        self.cache_dir = Path(cache_dir)
        self.enabled = enabled
        # Replaceable in tests: a simulated clock for the rate window, a sleeping function,
        # and a wall-clock for cache expiry.
        self._clock = time.monotonic
        self._sleep = time.sleep
        self._now = time.time
        self._rate_lock = threading.Lock()
        self._stamps: deque[float] = deque()
        self._cache_lock = threading.Lock()
        self._memory: dict[str, tuple[float, dict]] = {}

    # -------------------------------------------------------------- cache
    def _cache_key(self, path: str, params: dict | None) -> str:
        raw = path
        if params:
            raw += "?" + urllib.parse.urlencode(sorted((str(k), str(v)) for k, v in params.items()))
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def _cache_get(self, key: str):
        now = self._now()
        with self._cache_lock:
            entry = self._memory.get(key)
            if entry is not None and entry[0] > now:
                return entry[1]
            if entry is not None:
                self._memory.pop(key, None)
        path = self.cache_dir / (key + ".json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return _MISS
        try:
            expires = float(data["expires_at"])
        except (KeyError, TypeError, ValueError):
            return _MISS
        payload = data.get("payload")
        if not isinstance(payload, dict) or expires <= now:
            return _MISS
        with self._cache_lock:
            self._memory[key] = (expires, payload)
        return payload

    def _cache_put(self, key: str, payload: dict, ttl: float) -> None:
        if ttl <= 0:
            return
        now = self._now()
        expires = now + ttl
        with self._cache_lock:
            self._memory[key] = (expires, payload)
            if len(self._memory) > MEMORY_CACHE_MAX:
                # Borne de la mémoire d’un serveur qui tourne des mois : les entrées expirées partent,
                # puis celles qui expirent le plus tôt, jusqu’aux trois quarts du plafond.
                for stale in [k for k, (exp, _) in self._memory.items() if exp <= now]:
                    del self._memory[stale]
                if len(self._memory) > MEMORY_CACHE_MAX:
                    order = sorted(self._memory, key=lambda k: self._memory[k][0])
                    for stale in order[:len(self._memory) - MEMORY_CACHE_MAX * 3 // 4]:
                        del self._memory[stale]
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            target = self.cache_dir / (key + ".json")
            tmp = target.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"expires_at": expires, "payload": payload}, f, ensure_ascii=False)
            os.replace(tmp, target)
        except OSError as exc:
            log.info("deezer cache write failed: %s", exc)

    # -------------------------------------------------------------- rate limit
    def _throttle(self) -> None:
        """Sliding window: never more than RATE_LIMIT calls started in RATE_WINDOW seconds."""
        with self._rate_lock:
            now = self._clock()
            stamps = self._stamps
            while stamps and now - stamps[0] >= RATE_WINDOW:
                stamps.popleft()
            if len(stamps) >= RATE_LIMIT:
                wait = RATE_WINDOW - (now - stamps[0])
                if wait > 0:
                    self._sleep(wait + 0.001)
                now = self._clock()
                while stamps and now - stamps[0] >= RATE_WINDOW:
                    stamps.popleft()
            stamps.append(now)

    # -------------------------------------------------------------- HTTP
    def _get_json(self, path: str, params: dict | None = None) -> dict:
        """One HTTP GET against api.deezer.com. Raises on any failure (callers catch)."""
        url = self.BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read()
        return json.loads(raw.decode("utf-8"))

    def _request(self, path: str, params: dict | None = None, ttl: float = SEARCH_TTL,
                 default=None):
        """Cached, rate-limited GET. Never raises; returns `default` on any failure."""
        if not self.enabled:
            return default
        key = self._cache_key(path, params)
        cached = self._cache_get(key)
        if cached is not _MISS:
            return cached
        payload = None
        for attempt in (0, 1):
            self._throttle()
            try:
                payload = self._get_json(path, params)
            except Exception as exc:
                log.info("deezer request failed %s: %s", path, exc)
                return default
            if not isinstance(payload, dict):
                log.info("deezer response is not an object: %s", path)
                return default
            error = payload.get("error")
            if not error:
                break
            code = error.get("code") if isinstance(error, dict) else None
            message = error.get("message") if isinstance(error, dict) else error
            if code == 4 and attempt == 0:
                log.info("deezer quota reached, retrying once in %.0f s", QUOTA_WAIT)
                self._sleep(QUOTA_WAIT)
                continue
            log.info("deezer error %s: %s", code, message)
            return default
        if not isinstance(payload, dict) or payload.get("error"):
            return default
        self._cache_put(key, payload, ttl)
        return payload

    # -------------------------------------------------------------- normalizers
    @staticmethod
    def _track(data: dict, album: dict | None = None) -> dict:
        raw_album = data.get("album")
        al: dict = raw_album if isinstance(raw_album, dict) else (album or {})
        raw_artist = data.get("artist")
        artist: dict = raw_artist if isinstance(raw_artist, dict) else {}

        return {
            "id": _int_or_none(data.get("id")),
            "title": data.get("title"),
            "artist": artist.get("name"),
            "artist_id": _int_or_none(artist.get("id")),
            "album": al.get("title"),
            "album_id": _int_or_none(al.get("id")),
            "duration": _int_or_none(data.get("duration")),
            "isrc": data.get("isrc") or al.get("isrc"),
            "track_position": _int_or_none(data.get("track_position")),
            "disk_number": _int_or_none(data.get("disk_number")),
            "cover": _cover(al.get("cover_xl"), al.get("cover_big"), al.get("cover_medium"),
                            al.get("cover"), data.get("cover_xl")),
            "release_date": data.get("release_date") or al.get("release_date"),
        }

    @staticmethod
    def _artist(data: dict) -> dict:
        return {
            "id": _int_or_none(data.get("id")),
            "name": data.get("name"),
            "picture": _cover(data.get("picture_xl"), data.get("picture_big"),
                              data.get("picture_medium"), data.get("picture")),
            "nb_fan": _int_or_none(data.get("nb_fan")),
        }

    @staticmethod
    def _album(data: dict) -> dict:
        artist = data.get("artist") if isinstance(data.get("artist"), dict) else {}
        # Les artistes principaux (rôle « Main ») : un album peut en avoir plusieurs (REPLICA 2,
        # Hologram Lo’ et Huntrill). Seul /album/{id} les donne ; les listes rendent [].
        contributors = [
            {"id": _int_or_none(c.get("id")), "name": c.get("name")}
            for c in (data.get("contributors") or [])
            if isinstance(c, dict) and c.get("name") and (c.get("role") or "Main") == "Main"
        ]
        return {
            "id": _int_or_none(data.get("id")),
            "title": data.get("title"),
            "artist": artist.get("name"),
            "artist_id": _int_or_none(artist.get("id")),
            "contributors": contributors,
            "release_date": data.get("release_date"),
            "record_type": data.get("record_type"),
            "cover": _cover(data.get("cover_xl"), data.get("cover_big"),
                            data.get("cover_medium"), data.get("cover")),
            "nb_tracks": _int_or_none(data.get("nb_tracks")),
        }

    @staticmethod
    def _data(payload) -> list:
        if not isinstance(payload, dict):
            return []
        rows = payload.get("data")
        return rows if isinstance(rows, list) else []

    # -------------------------------------------------------------- public API
    def search_track(self, query: str, limit: int = 5) -> list[dict]:
        """GET /search?q=... → list of Track."""
        query = (query or "").strip()
        if not query:
            return []
        payload = self._request("/search", {"q": query, "limit": max(1, int(limit))},
                                ttl=SEARCH_TTL, default=None)
        return [self._track(row) for row in self._data(payload) if isinstance(row, dict)]

    def track_by_isrc(self, isrc: str) -> dict | None:
        """GET /track/isrc:{ISRC} → Track or None."""
        isrc = (isrc or "").strip().upper()
        if not isrc:
            return None
        payload = self._request(f"/track/isrc:{isrc}", None, ttl=TRACK_TTL, default=None)
        if not payload or not payload.get("id"):
            return None
        return self._track(payload)

    def reference_duration(self, title: str, artist: str | None = None, isrc: str | None = None) -> float | None:
        """Best reference duration in seconds: ISRC lookup first, then the best search hit
        whose artist matches. None when nothing reliable is found."""
        if isrc:
            hit = self.track_by_isrc(isrc)
            if hit and hit.get("duration"):
                return float(hit["duration"])
        query = " ".join(part for part in ((artist or "").strip(), (title or "").strip()) if part)
        if not query:
            return None
        for hit in self.search_track(query, limit=5):
            if not hit.get("duration"):
                continue
            if artist and name_key(hit.get("artist")) != name_key(artist):
                continue
            return float(hit["duration"])
        return None

    def search_album(self, query: str, limit: int = 5) -> list[dict]:
        """GET /search/album?q=... → list of Album (flat rows, not wrapped in `album`)."""
        query = (query or "").strip()
        if not query:
            return []
        payload = self._request("/search/album", {"q": query, "limit": max(1, int(limit))},
                                ttl=SEARCH_TTL, default=None)
        return [self._album(row) for row in self._data(payload) if isinstance(row, dict) and row.get("id")]

    def search_artist(self, name: str, limit: int = 5) -> list[dict]:
        """GET /search/artist?q=... → list of Artist."""
        name = (name or "").strip()
        if not name:
            return []
        payload = self._request("/search/artist", {"q": name, "limit": max(1, int(limit))},
                                ttl=SEARCH_TTL, default=None)
        return [self._artist(row) for row in self._data(payload) if isinstance(row, dict)]

    def artist(self, deezer_id: int) -> dict | None:
        """GET /artist/{id} → Artist or None."""
        payload = self._request(f"/artist/{int(deezer_id)}", None, ttl=ARTIST_TTL, default=None)
        if not payload or not payload.get("id"):
            return None
        return self._artist(payload)

    def artist_albums(self, deezer_id: int, limit: int = 100,
                      max_albums: int = ALBUMS_MAX_ALBUMS) -> list[dict]:
        """GET /artist/{id}/albums → every page, list of Album, newest release first.

        `limit` is the size of one page (Deezer caps a page at 100). The client follows the
        `next` link until the catalogue is exhausted, so an artist with more than a hundred
        releases stays complete; ALBUMS_MAX_PAGES and `max_albums` stop a runaway walk, and each
        page keeps its own cache entry under ALBUMS_TTL like every other request.
        """
        deezer_id = int(deezer_id)
        page_size = max(1, min(int(limit), 100))
        ceiling = max(1, int(max_albums))
        albums: list[dict] = []
        seen: set[int] = set()
        index = 0
        for _ in range(ALBUMS_MAX_PAGES):
            params: dict[str, int] = {"limit": page_size}
            if index:
                params["index"] = index
            payload = self._request(f"/artist/{deezer_id}/albums", params,
                                    ttl=ALBUMS_TTL, default=None)
            if not payload:
                break
            rows = [self._album(row) for row in self._data(payload) if isinstance(row, dict)]
            for album in rows:
                album_id = album.get("id")
                if album_id is not None:
                    if album_id in seen:
                        continue
                    seen.add(album_id)
                albums.append(album)
                if len(albums) >= ceiling:
                    break
            if len(albums) >= ceiling:
                break
            next_url = payload.get("next")
            if not next_url:
                break
            index = _next_index(next_url, index + (len(rows) or page_size))
        albums.sort(key=lambda a: (a.get("release_date") or ""), reverse=True)
        return albums[:ceiling]

    def top_tracks(self, deezer_id: int, limit: int = 10) -> list[dict]:
        """GET /artist/{id}/top?limit= → list of Track, most popular first.

        Same cache, same Track shape as album_tracks: the artist page reads it like a tracklist."""
        payload = self._request(f"/artist/{int(deezer_id)}/top", {"limit": max(1, int(limit))},
                                ttl=TOP_TTL, default=None)
        rows = [self._track(row) for row in self._data(payload) if isinstance(row, dict)]
        return rows[:max(1, int(limit))]

    def album(self, album_id: int) -> dict | None:
        """GET /album/{id} → Album with an extra key `tracks: list[Track]`, or None.

        Tracks always come out in tracklist order (disc, then position), never in the order
        the API happened to paginate them; `sort_tracks` documents the fallback."""
        payload = self._request(f"/album/{int(album_id)}", None, ttl=ALBUM_TTL, default=None)
        if not payload or not payload.get("id"):
            return None
        result = self._album(payload)
        rows = self._data(payload.get("tracks")) if isinstance(payload.get("tracks"), dict) else []
        tracks = [self._track(row, payload) for row in rows if isinstance(row, dict)]
        # Mesuré sur la vraie API : les pistes intégrées à /album/{id} arrivent dans l'ordre de
        # l'album mais sans `track_position` ni `disk_number`. Les trier tomberait sur le repli
        # alphabétique : on numérote d'après l'ordre reçu, ce qui donne aussi le bon numéro de
        # piste aux fichiers téléchargés.
        if tracks and not any(t.get("track_position") for t in tracks):
            for index, track in enumerate(tracks, start=1):
                track["track_position"] = index
                track["disk_number"] = track.get("disk_number") or 1
        result["tracks"] = sort_tracks(tracks)
        return result

    def album_tracks(self, album_id: int) -> list[dict]:
        """GET /album/{id}/tracks?limit=200 → list of Track in tracklist order (album fields filled
        from the album)."""
        meta = self.album(album_id)
        if meta and meta.get("tracks"):
            return meta["tracks"]
        payload = self._request(f"/album/{int(album_id)}/tracks", {"limit": 200},
                                ttl=ALBUM_TTL, default=None)
        context = meta or {"id": _int_or_none(album_id)}
        rows = [self._track(row, context) for row in self._data(payload) if isinstance(row, dict)]
        return sort_tracks(rows)

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        """GET /artist/{id}/related → list of Artist."""
        payload = self._request(f"/artist/{int(deezer_id)}/related", {"limit": max(1, int(limit))},
                                ttl=RELATED_TTL, default=None)
        return [self._artist(row) for row in self._data(payload) if isinstance(row, dict)][:max(1, int(limit))]
