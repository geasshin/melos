"""Deezer public API client (no key). OWNER: lot « recherche ».

Used for reference durations (search scoring), ISRC lookups, artist discographies,
related artists (mixes) and new releases (radar). Contract:

- `DeezerClient(cache_dir: Path, enabled: bool)`.
- Rate limit: at most 50 requests per 5 seconds, shared by all threads (token bucket + lock).
- Cache: JSON responses cached in memory and on disk under `cache_dir` with a TTL
  (search 1 h, artist albums 6 h, album tracks 7 days, related 7 days).
- Network failure, timeout (4 s), HTTP error or a Deezer `{"error": ...}` payload:
  log at INFO and return `[]` or `None`. Never raise to the caller.
- `enabled=False` (tests, --offline): every method returns `[]` or `None` without I/O.

Normalized shapes (plain dicts, all keys present, None when unknown):
    Track  {id, title, artist, artist_id, album, album_id, duration (int s), isrc, track_position,
            disk_number, cover (url), release_date}
    Artist {id, name, picture (url), nb_fan}
    Album  {id, title, artist, artist_id, release_date ('YYYY-MM-DD'), record_type ('album'|'single'|'ep'|'compile'),
            cover (url, big), nb_tracks}
"""
from __future__ import annotations

from pathlib import Path


class DeezerClient:
    BASE = "https://api.deezer.com"

    def __init__(self, cache_dir: Path, enabled: bool = True):
        self.cache_dir = Path(cache_dir)
        self.enabled = enabled

    def search_track(self, query: str, limit: int = 5) -> list[dict]:
        """GET /search?q=... → list of Track."""
        return []

    def track_by_isrc(self, isrc: str) -> dict | None:
        """GET /track/isrc:{ISRC} → Track or None."""
        return None

    def reference_duration(self, title: str, artist: str | None = None, isrc: str | None = None) -> float | None:
        """Best reference duration in seconds: ISRC lookup first, then the best search hit
        whose artist matches. None when nothing reliable is found."""
        return None

    def search_artist(self, name: str, limit: int = 5) -> list[dict]:
        """GET /search/artist?q=... → list of Artist."""
        return []

    def artist(self, deezer_id: int) -> dict | None:
        """GET /artist/{id} → Artist or None."""
        return None

    def artist_albums(self, deezer_id: int, limit: int = 100) -> list[dict]:
        """GET /artist/{id}/albums?limit=... → list of Album, newest release first."""
        return []

    def album(self, album_id: int) -> dict | None:
        """GET /album/{id} → Album with an extra key `tracks: list[Track]`, or None."""
        return None

    def album_tracks(self, album_id: int) -> list[dict]:
        """GET /album/{id}/tracks?limit=200 → list of Track (album fields filled from the album)."""
        return []

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        """GET /artist/{id}/related → list of Artist."""
        return []
