"""Spotify playlist import: public link, API with credentials, CSV export. OWNER: lot « Spotify et réglages ».

Measured on 6 December 2026: the public embed page https://open.spotify.com/embed/playlist/<id>
carries a __NEXT_DATA__ JSON with the first 100 tracks (title, "subtitle" = artists, duration in ms,
uri), without any account. The Web API needs a free developer app (client id + secret, client
credentials flow) and gives every track with album and ISRC; new apps are regularly refused some
endpoints. The CSV path (Exportify and similar exports) never depends on an account.

Contract (see docs/contrat.md § Import Spotify):

    parse_link(url: str) -> tuple[str, str]       # ("playlist"|"album", id); raises HttpError(422, code="invalid_link")
    fetch_playlist(app, url: str) -> ImportPreview
        1. API when credentials are configured (settings 'spotify_client_id'/'spotify_client_secret');
           on 401/403/404 from the API, fall back to the embed page and say so in `notes`.
        2. Embed page otherwise. `truncated` = True when the embed gave exactly 100 tracks
           (the real total is unknown): the UI suggests the CSV path for the rest.
        Network failure → HttpError(502, code="spotify_unreachable"), French message.
    parse_csv(app, text: str, name: str | None = None) -> ImportPreview
        Header aliases (case/accents-insensitive, FR and EN): title ← "Track Name", "Titre", "Name", "title", "Song";
        artist ← "Artist Name(s)", "Artiste", "Artist", "artists"; album ← "Album Name", "Album";
        isrc ← "ISRC"; duration ← "Duration (ms)" (ms) or "Duration"/"Durée" ("m:ss" or seconds).
        Separator sniffed (comma or semicolon). Multiple artists "A, B" or "A;B": first is primary.
        Missing title or artist column → HttpError(422, code="csv_columns") naming what is missing.

    ImportPreview = {"source": "api"|"embed"|"csv", "name", "owner", "cover" (proxied url|None),
                     "total" (int|None), "truncated": bool, "notes": [str],
                     "items": [{"index", "title", "artist", "artists": [str], "album", "duration" (s|None),
                                "isrc", "uri", "in_library": track_id|None}]}
    `in_library` uses dlqueue.find_existing_track(isrc=..., title=..., artist=...).
    The client then posts the chosen items to POST /api/downloads/batch with source 'spotify'.
"""
from __future__ import annotations


def parse_link(url: str) -> tuple[str, str]:
    raise NotImplementedError


def fetch_playlist(app, url: str) -> dict:
    raise NotImplementedError


def parse_csv(app, text: str, name: str | None = None) -> dict:
    raise NotImplementedError
