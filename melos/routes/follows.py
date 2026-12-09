"""OWNER: lot « mix et suivi ».

POST   /api/artists/<id>/like  {liked: bool}  → {"artist": Artist}   (follows.set_artist_like)
GET    /api/radar                        → follows.radar_view
POST   /api/radar/check                  → {"job": state}   (follows.start_check)
POST   /api/radar/retention              → follows.apply_retention
GET    /api/artists/<id>/discography     → follows.discography

Les routes /api/follows ont disparu avec le schéma 16 : aimer un artiste suffit à le mettre sous
le Radar, il n’y a plus d’abonnement à créer ni à retirer.
"""
from __future__ import annotations

from .. import follows
from ..http import HttpError, route


@route("POST", "/api/artists/<int:artist_id>/like")
def artist_like(req):
    body = req.json()
    if not isinstance(body.get("liked"), bool):
        raise HttpError(422, "Indique si l’artiste est aimé.", "liked_invalid")
    return follows.set_artist_like(req.app, req.params["artist_id"], body["liked"])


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
