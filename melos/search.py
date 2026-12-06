"""Catalogue search and resolution of a (title, artist) into one YouTube Music video. OWNER: lot « recherche ».

    search_catalog(app, query: str, limit: int = 10) -> dict
        {"query", "reference": {"duration", "title", "artist", "source": "deezer"} | None,
         "best": Candidate | None, "needs_choice": bool, "candidates": [Candidate]}
        Candidate = ytmusic candidate + scoring {score, reasons, flags} + client fields:
            "thumbnail": proxied url (models.image_proxy_url of the big thumbnail),
            "thumbnail_raw": the original big url (sent back by the client when downloading),
            "in_library": track id if this video_id (or same artist+title) is already in the library, else None,
            "download": the active download {id, status, progress} for this video_id, else None.
        Raises HttpError(503) with a French message when the catalogue is unavailable.

    resolve_track(app, title: str, artist: str | None, album: str | None = None,
                  duration: float | None = None, isrc: str | None = None) -> dict
        Used by batch flows (Spotify import, radar, album download), without a human.
        {"best": Candidate | None, "needs_choice": bool, "candidates": [Candidate (max 5)]}
        Query "<artist> <title>"; reference duration = `duration` if given, else Deezer (ISRC first).
        Raises ytmusic.CatalogUnavailable when the catalogue cannot be reached.

The Deezer reference is a convenience, never a dependency: a failed Deezer call leaves
`reference` to None, and a reference that names another song than the one asked for is dropped
before it can rank anything. The ranking simply runs without duration or album signals.
The SQLite connection is opened only after every network call has returned.
"""
from __future__ import annotations

import logging

from . import dlqueue, scoring
from .http import HttpError
from .covers import bigger_thumbnail
from .models import image_proxy_url
from .ytmusic import CatalogUnavailable

log = logging.getLogger("melos.search")

CATALOG_ERROR = "Le catalogue YouTube Music ne répond pas. Réessaie dans un instant."


def _names_the_query(title: str | None, query: str) -> bool:
    """False when Deezer answered with a song the query never mentions.

    Measured: « Tiakola Mele » comes back as « Mélo Décalé », and « Laylow Mauvais djo » as the
    catalogue of an artist literally named Mauvais djo. Using that title would rank candidates
    against the wrong song, so the whole reference is dropped instead.
    """
    wanted = set(scoring.normalize(query).split())
    found = set(scoring.normalize(title).split())
    return not wanted or bool(found & wanted)


def _reference(app, query: str) -> tuple[dict | None, str | None, str | None, str | None, float | None]:
    """Deezer's best guess for this query: (public reference, title, artist, album, duration)."""
    try:
        hits = app.deezer.search_track(query, limit=3) or []
    except Exception as exc:  # a broken Deezer must never fail a search
        log.info("deezer reference failed for %r: %s", query, exc)
        return None, None, None, None, None
    if not hits:
        return None, None, None, None, None
    first = hits[0]
    title, artist, album = first.get("title"), first.get("artist"), first.get("album")
    if not _names_the_query(title, query):
        log.info("deezer reference for %r names %r: ignored", query, title)
        return None, None, None, None, None
    duration = first.get("duration")
    reference = {"duration": duration, "title": title, "artist": artist, "source": "deezer"}
    if not artist or scoring.fold(artist) not in scoring.fold(query):
        # The reference names an artist the user did not type: keep its duration and album,
        # but do not force a title/artist identity the query never asked for.
        title = artist = None
    return reference, title, artist, album, duration


def _attach_client_fields(app, candidates: list[dict]) -> None:
    """Add thumbnail proxies, library hits and active downloads. Runs one short DB connection."""
    if not candidates:
        return
    with app.db() as conn:
        for cand in candidates:
            raw = cand.get("thumbnail")
            cand["thumbnail_raw"] = raw
            # The list shows 48-96 px covers: ask the proxy for 226 px, keep the big one to store.
            cand["thumbnail"] = image_proxy_url(bigger_thumbnail(raw, 226) if raw else raw)
            cand["in_library"] = dlqueue.find_existing_track(
                conn, video_id=cand.get("video_id"), title=cand.get("title"), artist=cand.get("artist"))
            active = dlqueue.active_download_for_video(conn, cand.get("video_id") or "")
            cand["download"] = ({"id": active["id"], "status": active["status"],
                                 "progress": active["progress"]} if active else None)


def search_catalog(app, query: str, limit: int = 10) -> dict:
    query = (query or "").strip()
    reference, ref_title, ref_artist, ref_album, ref_duration = _reference(app, query)
    try:
        raw = app.ytm.search_songs(query, limit=max(1, int(limit)))
    except CatalogUnavailable as exc:
        raise HttpError(503, CATALOG_ERROR, "catalog_unavailable") from exc
    candidates = scoring.rank(raw, query, ref_title, ref_artist, ref_duration, ref_album=ref_album)
    _attach_client_fields(app, candidates)
    return {
        "query": query,
        "reference": reference,
        "best": candidates[0] if candidates else None,
        "needs_choice": scoring.needs_choice(candidates),
        "candidates": candidates,
    }


def resolve_track(app, title: str, artist: str | None, album: str | None = None,
                  duration: float | None = None, isrc: str | None = None) -> dict:
    title = (title or "").strip()
    artist = (artist or "").strip() or None
    if not title and not artist:
        return {"best": None, "needs_choice": False, "candidates": []}
    query = " ".join(part for part in (artist, title) if part)
    ref_duration = duration
    if ref_duration is None:
        try:
            ref_duration = app.deezer.reference_duration(title, artist, isrc)
        except Exception as exc:  # never fail a resolution on Deezer
            log.info("deezer reference failed for %r: %s", query, exc)
            ref_duration = None
    raw = app.ytm.search_songs(query, limit=10)
    ranked = scoring.rank(raw, query, title or None, artist, ref_duration, ref_album=album)
    candidates = ranked[:5]
    _attach_client_fields(app, candidates)
    return {
        "best": candidates[0] if candidates else None,
        "needs_choice": scoring.needs_choice(candidates),
        "candidates": candidates,
    }
