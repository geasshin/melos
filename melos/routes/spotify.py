"""OWNER: lot « Spotify et réglages ».

POST /api/spotify/parse   {url}                      → spotify.fetch_playlist
POST /api/spotify/csv     text/csv body, or {csv, name}  → spotify.parse_csv
"""
from __future__ import annotations

from .. import spotify
from ..http import HttpError, route


@route("POST", "/api/spotify/parse")
def parse(req):
    url = req.json().get("url")
    if not isinstance(url, str) or not url.strip():
        raise HttpError(422, "Colle le lien d’une playlist Spotify.", "invalid_link")
    return spotify.fetch_playlist(req.app, url)


@route("POST", "/api/spotify/csv")
def parse_csv(req):
    content_type = (req.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if content_type == "application/json":
        data = req.json()
        text = data.get("csv")
        name = data.get("name")
        if not isinstance(text, str):
            raise HttpError(422, "Le fichier CSV est vide.", "csv_empty")
        if name is not None and not isinstance(name, str):
            raise HttpError(422, "Le nom de la playlist doit être du texte.", "invalid_name")
    else:
        text = req.text()
        name = req.q("name")
    if not text.strip():
        raise HttpError(422, "Le fichier CSV est vide.", "csv_empty")
    return spotify.parse_csv(req.app, text, name)
