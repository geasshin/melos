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
"""
from __future__ import annotations


def search_catalog(app, query: str, limit: int = 10) -> dict:
    raise NotImplementedError


def resolve_track(app, title: str, artist: str | None, album: str | None = None,
                  duration: float | None = None, isrc: str | None = None) -> dict:
    raise NotImplementedError
