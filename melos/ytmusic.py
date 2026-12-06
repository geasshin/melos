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


class CatalogUnavailable(RuntimeError):
    pass


class YTMusicClient:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def search_songs(self, query: str, limit: int = 10) -> list[dict]:
        raise CatalogUnavailable("Recherche du catalogue pas encore branchée.")
