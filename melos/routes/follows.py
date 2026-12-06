"""OWNER: lot « mix et suivi ».

GET    /api/follows                      → follows.list_follows
POST   /api/follows   {artist_id} | {name} | {deezer_id}   → {"follow": Follow}
DELETE /api/follows/<id>                 → {"ok": true}
GET    /api/radar                        → follows.radar_view
POST   /api/radar/check                  → {"job": state}   (follows.start_check)
POST   /api/radar/retention              → follows.apply_retention
GET    /api/artists/<id>/discography     → follows.discography
"""
from __future__ import annotations

from .. import follows
from ..http import HttpError, route


@route("GET", "/api/follows")
def list_(req):
    return follows.list_follows(req.app)


@route("POST", "/api/follows")
def create(req):
    data = req.json()
    artist_id = data.get("artist_id")
    name = data.get("name")
    deezer_id = data.get("deezer_id")
    if artist_id is None and deezer_id is None and not str(name or "").strip():
        raise HttpError(422, "Indique un artiste à suivre.", "artist_required")
    if artist_id is not None:
        try:
            artist_id = int(artist_id)
        except (TypeError, ValueError):
            raise HttpError(422, "Identifiant d’artiste invalide.", "artist_id_invalid")
    if deezer_id is not None:
        try:
            deezer_id = int(deezer_id)
        except (TypeError, ValueError):
            raise HttpError(422, "Identifiant d’artiste invalide.", "deezer_id_invalid")
    return {"follow": follows.follow(req.app, artist_id=artist_id, name=name, deezer_id=deezer_id)}


@route("DELETE", "/api/follows/<int:follow_id>")
def delete(req):
    follows.unfollow(req.app, req.params["follow_id"])
    return {"ok": True}


@route("GET", "/api/radar")
def radar(req):
    return follows.radar_view(req.app)


@route("POST", "/api/radar/check")
def check(req):
    return {"job": follows.start_check(req.app)}


@route("POST", "/api/radar/retention")
def retention(req):
    return follows.apply_retention(req.app)


@route("GET", "/api/artists/<int:artist_id>/discography")
def discography(req):
    return follows.discography(req.app, req.params["artist_id"])
