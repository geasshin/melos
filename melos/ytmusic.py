"""YouTube Music catalogue search through ytmusicapi (unauthenticated). OWNER: lot « recherche ».

Contract:
- `YTMusicClient(enabled: bool)`; the `ytmusicapi.YTMusic()` instance is created lazily
  on first use and guarded by a lock (thread-safe).
- `search_songs(query, limit=10) -> list[Candidate]` searches the catalogue **without the
  `songs` filter** and keeps `song` and `video` results. The filter hides whole recordings:
  measured, « PNL Au DD » never comes out of it, and « Jul La bandite » only exists as the
  label's video. The `songs` shelf is searched as well, because it alone carries durations
  and albums in a usable shape. When the query names an album, that album's tracklist is
  added too: it holds the album version (Au DD: 4:08) where the search only offers the clip
  (4:51). At most `limit` candidates come back, the most on-title first.
- Network or parsing failure raises `CatalogUnavailable` with a French message. A single
  failed request among the three does not fail the search when another one answered.
- `enabled=False` raises `CatalogUnavailable("Recherche désactivée (mode hors ligne).")`.

Candidate (raw, before scoring):
    {video_id, title, artists: [str], artist (first artist), album (str|None), album_id (str|None),
     duration (int seconds|None), video_type ('ATV'|'OMV'|'UGC'|'OFFICIAL_SOURCE_MUSIC'|None),
     thumbnail (large url, see covers.bigger_thumbnail), is_explicit (bool), year (int|None)}

`videoType` comes as MUSIC_VIDEO_TYPE_ATV etc.; strip the prefix. A video's credit line
(« JuL - La Bandite // Clip officiel // 2019 ») is split so the performer, not the channel,
names the artist.
"""
from __future__ import annotations

import logging
import re
import threading

from .covers import bigger_thumbnail
from .models import name_key

log = logging.getLogger("melos.ytmusic")

UNAVAILABLE = "Le catalogue YouTube Music ne répond pas. Réessaie dans un instant."
DISABLED = "Recherche désactivée (mode hors ligne)."
VIDEO_TYPE_PREFIX = "MUSIC_VIDEO_TYPE_"

# One page of each shelf is enough to rank; the client only shows three.
POOL_LIMIT = 20
# An album named by the query is worth one extra request; two at the very most.
MAX_ALBUM_FETCHES = 2
ALBUM_TRACKS_MAX = 30

KEPT_TYPES = ("song", "video")

_BRACKETS_RE = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_DESCRIPTION_RE = re.compile(r"\s*//.*$")
_CREDIT_RE = re.compile(r"^(?P<artist>[^-–—]{2,40}?)\s+[-–—]\s+(?P<title>\S.*)$")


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


def _artist_names(item: dict) -> list[str]:
    artists = []
    for a in item.get("artists") or []:
        if isinstance(a, dict) and a.get("name"):
            artists.append(str(a["name"]).strip())
        elif isinstance(a, str) and a.strip():
            artists.append(a.strip())
    return [name for name in artists if name]


def _video_credit(title: str) -> tuple[str, str | None]:
    """« JuL - La Bandite // Clip officiel // 2019 » → ('La Bandite', 'JuL').

    Only for videos: the shelf credits the channel, and the performer is in the title.
    """
    cleaned = _DESCRIPTION_RE.sub("", title or "").strip() or (title or "")
    match = _CREDIT_RE.match(cleaned)
    if not match:
        return cleaned, None
    artist, rest = match.group("artist").strip(), match.group("title").strip()
    if len(rest) < 2 or len(artist.split()) > 4 or not re.search(r"\w", rest):
        return cleaned, None
    return rest, artist


def parse_song(item: dict) -> dict:
    """Turn one ytmusicapi result (song shelf, video shelf or album track) into a raw Candidate."""
    title = (item.get("title") or "").strip()
    artists = _artist_names(item)
    if (item.get("resultType") or "").lower() == "video":
        title, credit = _video_credit(title)
        if credit and all(name_key(credit) != name_key(name) for name in artists):
            artists.insert(0, credit)
    album = item.get("album") or None
    if isinstance(album, dict):
        album_name, album_id = album.get("name"), album.get("id")
    else:
        album_name, album_id = (str(album) if album else None), None
    return {
        "video_id": item.get("videoId") or item.get("video_id"),
        "title": title,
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


def _title_tokens(text: str | None) -> set[str]:
    """Identity tokens of a title: bracketed asides (versions, features) are dropped."""
    return {token for token in name_key(_BRACKETS_RE.sub(" ", text or "")).split() if token}


def _artist_tokens(cand: dict) -> set[str]:
    """Mots du ou des artistes d'un candidat, pour reconnaître celui que la requête nomme."""
    names = [cand.get("artist") or "", *(cand.get("artists") or [])]
    tokens: set[str] = set()
    for name in names:
        tokens |= _title_tokens(name)
    return tokens


def _query_tokens(text: str | None) -> set[str]:
    return {token for token in name_key(text or "").split() if token}


def _title_in_query(title: str | None, query_tokens: set[str]) -> bool:
    tokens = _title_tokens(title)
    return bool(tokens) and tokens <= query_tokens


def _richness(cand: dict) -> tuple:
    """A shelf song carries a duration and an album; a video often carries neither."""
    return (cand.get("duration") is not None, bool(cand.get("album")), bool(cand.get("video_type")))


def _merge(base: dict, fresh: dict) -> dict:
    merged = dict(base)
    for key, value in fresh.items():
        if value not in (None, "", []):
            merged[key] = value
    return merged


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

    def video(self, video_id: str) -> dict:
        """Titre, auteur et durée réels d'une vidéo : sert à vérifier un fichier déjà téléchargé."""
        if not video_id:
            raise CatalogUnavailable("Pas d’identifiant vidéo.")
        info = self._instance().get_song(video_id) or {}
        details = info.get("videoDetails") or {}
        return {
            "video_id": video_id,
            "title": details.get("title"),
            "author": details.get("author"),
            "duration": int(details["lengthSeconds"]) if str(details.get("lengthSeconds") or "").isdigit() else None,
        }

    def _shelf(self, client, query: str, limit: int, filter_: str | None = None) -> list[dict] | None:
        """One shelf; None when the request itself failed (the caller decides what to do)."""
        try:
            return list(client.search(query, filter=filter_, limit=limit) or [])
        except Exception as exc:
            log.info("ytmusic search failed for %r (filter=%s): %s", query, filter_, exc)
            return None

    def _album_tracks(self, client, query: str, items: list[dict]) -> list[dict]:
        """Tracklists of the albums the query names: they carry the album version's duration."""
        query_tokens = _query_tokens(query)
        tracks: list[dict] = []
        fetched = 0
        for item in items:
            if fetched >= MAX_ALBUM_FETCHES or len(tracks) >= ALBUM_TRACKS_MAX:
                break
            if item.get("resultType") != "album" or not item.get("browseId"):
                continue
            if not _title_in_query(item.get("title"), query_tokens):
                continue
            artists = [str(a.get("name")) for a in item.get("artists") or []
                       if isinstance(a, dict) and a.get("name")]
            if artists and not any(_query_tokens(name) & query_tokens for name in artists):
                continue
            try:
                album = client.get_album(item["browseId"]) or {}
            except Exception as exc:
                log.info("ytmusic album lookup failed for %r: %s", item.get("browseId"), exc)
                continue
            fetched += 1
            for track in album.get("tracks") or []:
                if isinstance(track, dict):
                    tracks.append({**track, "resultType": "song"})
        return tracks[:ALBUM_TRACKS_MAX]

    def search_songs(self, query: str, limit: int = 10) -> list[dict]:
        if not self.enabled:
            raise CatalogUnavailable(DISABLED)
        client = self._instance()
        query = (query or "").strip()
        requested = max(1, int(limit))
        pool_size = max(POOL_LIMIT, requested * 2)
        free = self._shelf(client, query, pool_size)
        shelf = self._shelf(client, query, pool_size, "songs") or []
        if free is None and not shelf:
            raise CatalogUnavailable(UNAVAILABLE)
        album_tracks = self._album_tracks(client, query, free or [])
        try:
            candidates = self._candidates([*album_tracks, *shelf, *(free or [])])
        except Exception as exc:
            log.info("ytmusic result parsing failed for %r: %s", query, exc)
            raise CatalogUnavailable(UNAVAILABLE) from exc
        query_tokens = _query_tokens(query)
        # The clip and the album version of the same recording are one video id: the shelf
        # or album copy (duration, album) replaces the bare video copy, whichever came first.
        # On-titled candidates come first, then the ones whose duration and album can be
        # checked: a bare video must not push the labelled track out of the limit.
        # Le nom de l'artiste de la requête doit passer avant la richesse de la fiche : sans ça une
        # reprise homonyme mieux documentée (album, durée) passe devant l'enregistrement demandé.
        candidates.sort(key=lambda cand: (
            -len(_title_tokens(cand.get("title")) & query_tokens),
            -len(_artist_tokens(cand) & query_tokens),
            0 if cand.get("duration") is not None else 1,
            0 if cand.get("album") else 1,
        ))
        return candidates[:requested]

    @staticmethod
    def _candidates(items: list[dict]) -> list[dict]:
        candidates: list[dict] = []
        index: dict[str, int] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            if (item.get("resultType") or "").lower() not in KEPT_TYPES:
                continue
            cand = parse_song(item)
            video_id = cand.get("video_id")
            if not video_id:
                continue
            position = index.get(video_id)
            if position is None:
                index[video_id] = len(candidates)
                candidates.append(cand)
                continue
            current = candidates[position]
            if _richness(cand) > _richness(current):
                candidates[position] = _merge(current, cand)
            else:
                candidates[position] = _merge(cand, current)
        return candidates
