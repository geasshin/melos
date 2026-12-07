"""Metadata routes (database only: the audio file is never touched). OWNER: lot « métadonnées ».

PATCH /api/tracks/<id>  {title?, artist?, album?, year?, track_no?, disc_no?}
    → {"track": Track, "edited": ["title", …]}   # les champs corrigés à la main, cumulés
    422 unknown_field | no_fields | title_invalid | artist_invalid | album_invalid |
        year_invalid | track_no_invalid | disc_no_invalid
    404 track_not_found

PATCH /api/albums/<id>  {title?, artist?, year?} → {"album": Album}
    422 unknown_field | no_fields | title_invalid | artist_invalid | year_invalid
    404 album_not_found | 409 album_exists

GET   /api/artists/<id>/merge-preview?into=<id2>
    → {"from": Artist, "into": Artist, "tracks": n, "albums": n, "conflicts": [titres]}
    404 artist_not_found | 422 same_artist | artist_invalid

POST  /api/artists/<id>/merge  {into} → {"artist": Artist}
    404 artist_not_found | 422 same_artist | artist_invalid

POST  /api/albums/<id>/cover   corps image brut (Content-Type image/*) ou {"url": …}
    → {"album": Album}
    413 image_too_large | 422 image_invalid | image_missing | image_host_refused |
        image_unavailable | 404 album_not_found
"""
from __future__ import annotations

from .. import covers, edit
from ..http import route


@route("PATCH", "/api/tracks/<int:track_id>")
def patch_track(req):
    return edit.update_track(req.app, req.params["track_id"], req.json())


@route("PATCH", "/api/albums/<int:album_id>")
def patch_album(req):
    return {"album": edit.update_album(req.app, req.params["album_id"], req.json())}


@route("GET", "/api/artists/<int:artist_id>/merge-preview")
def merge_preview(req):
    return edit.merge_preview(req.app, req.params["artist_id"], req.q("into"))


@route("POST", "/api/artists/<int:artist_id>/merge")
def merge_artists(req):
    return {"artist": edit.merge_artists(req.app, req.params["artist_id"], req.json().get("into"))}


@route("POST", "/api/albums/<int:album_id>/cover")
def album_cover(req):
    """Une image téléversée (corps brut) ou une adresse d’un hôte autorisé ({"url": …})."""
    content_type = (req.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if content_type == "application/json":
        url = req.json().get("url")
        return {"album": covers.set_album_cover(req.app, req.params["album_id"], url=url)}
    return {"album": covers.set_album_cover(req.app, req.params["album_id"], data=req.body)}
