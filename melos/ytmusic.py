"""YouTube Music catalogue search through ytmusicapi (unauthenticated). OWNER: lot « recherche ».

Contract:
- `YTMusicClient(enabled: bool)`; the `ytmusicapi.YTMusic()` instance is created lazily
  on first use and guarded by a lock (thread-safe).
- `search_songs(query, limit=10) -> list[Candidate]` uses `filter="songs"`.
- Network or parsing failure raises `CatalogUnavailable` with a French message.
- `enabled=False` raises `CatalogUnavailable("Recherche désactivée (mode hors ligne).")`.

Candidate (raw, before scoring):
    {video_id, title, artists: [str], artist (first artist), album (str|None), album_id (str|None),
     duration (int seconds|None), video_type ('ATV'|'OMV'|'UGC'|'OFFICIAL_SOURCE_MUSIC'|None),
     thumbnail (large url, see covers.bigger_thumbnail), is_explicit (bool), year (int|None)}

`videoType` comes as MUSIC_VIDEO_TYPE_ATV etc.; strip the prefix.
"""
from __future__ import annotations

import logging
import threading

from .covers import bigger_thumbnail

log = logging.getLogger("melos.ytmusic")

UNAVAILABLE = "Le catalogue YouTube Music ne répond pas. Réessaie dans un instant."
DISABLED = "Recherche désactivée (mode hors ligne)."
VIDEO_TYPE_PREFIX = "MUSIC_VIDEO_TYPE_"


class CatalogUnavailable(RuntimeError):
    pass


def _duration_seconds(item: dict) -> int | None:
    seconds = item.get("duration_seconds")
    if isinstance(seconds, (int, float)) and seconds > 0:
        return int(seconds)
    text = item.get("duration")
    if isinstance(text, str) and ":" in text:
        try:
            parts = [int(p) for p in text.strip().split(":")]
        except ValueError:
            return None
        total = 0
        for part in parts:
            total = total * 60 + part
        return total or None
    return None


def _int_or_none(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _video_type(item: dict) -> str | None:
    raw = item.get("videoType") or item.get("video_type")
    if not raw:
        return None
    raw = str(raw)
    if raw.startswith(VIDEO_TYPE_PREFIX):
        raw = raw[len(VIDEO_TYPE_PREFIX):]
    return raw or None


def _thumbnail(item: dict) -> str | None:
    thumbs = item.get("thumbnails") or []
    best = None
    best_width = -1
    for thumb in thumbs:
        if not isinstance(thumb, dict) or not thumb.get("url"):
            continue
        width = thumb.get("width")
        width = width if isinstance(width, (int, float)) else 0
        if width >= best_width:
            best, best_width = thumb["url"], width
    if best is None and item.get("thumbnail"):
        best = item["thumbnail"]
    return bigger_thumbnail(best)


def parse_song(item: dict) -> dict:
    """Turn one ytmusicapi `songs` result into the raw Candidate shape."""
    artists = []
    for a in item.get("artists") or []:
        if isinstance(a, dict) and a.get("name"):
            artists.append(str(a["name"]))
        elif isinstance(a, str) and a.strip():
            artists.append(a.strip())
    album = item.get("album") or None
    if isinstance(album, dict):
        album_name, album_id = album.get("name"), album.get("id")
    else:
        album_name, album_id = (str(album) if album else None), None
    return {
        "video_id": item.get("videoId") or item.get("video_id"),
        "title": (item.get("title") or "").strip(),
        "artists": artists,
        "artist": artists[0] if artists else None,
        "album": album_name or None,
        "album_id": album_id,
        "duration": _duration_seconds(item),
        "video_type": _video_type(item),
        "thumbnail": _thumbnail(item),
        "is_explicit": bool(item.get("isExplicit") or item.get("is_explicit")),
        "year": _int_or_none(item.get("year")),
    }


class YTMusicClient:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._client = None
        self._lock = threading.Lock()

    def _instance(self):
        if not self.enabled:
            raise CatalogUnavailable(DISABLED)
        if self._client is None:
            with self._lock:
                if self._client is None:
                    try:
                        from ytmusicapi import YTMusic
                        self._client = YTMusic()
                    except Exception as exc:  # import or setup failure
                        log.info("ytmusicapi unavailable: %s", exc)
                        raise CatalogUnavailable(UNAVAILABLE) from exc
        return self._client

    def search_songs(self, query: str, limit: int = 10) -> list[dict]:
        if not self.enabled:
            raise CatalogUnavailable(DISABLED)
        client = self._instance()
        try:
            results = client.search(query, filter="songs", limit=max(1, int(limit)))
        except Exception as exc:
            log.info("ytmusic search failed for %r: %s", query, exc)
            raise CatalogUnavailable(UNAVAILABLE) from exc
        try:
            songs = [parse_song(item) for item in results or [] if isinstance(item, dict)]
        except Exception as exc:
            log.info("ytmusic result parsing failed for %r: %s", query, exc)
            raise CatalogUnavailable(UNAVAILABLE) from exc
        songs = [song for song in songs if song["video_id"]]
        # ytmusicapi treats `limit` as a hint and often returns a full page: honour the contract.
        return songs[:max(1, int(limit))]
