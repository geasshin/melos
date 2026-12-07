"""Playlist routes."""
from __future__ import annotations

from .. import playlists
from ..http import HttpError, route


@route("GET", "/api/playlists")
def list_(req):
    with req.app.db() as conn:
        return {"items": playlists.list_playlists(conn, include_radar=req.q("radar", "1") != "0")}


@route("POST", "/api/playlists")
def create(req):
    data = req.json()
    with req.app.db() as conn:
        pid = playlists.create(conn, data.get("name"), data.get("track_ids") or [])
        return {"playlist": playlists.playlist_json(conn, playlists.get_row(conn, pid))}


@route("GET", "/api/playlists/<int:pid>")
def detail(req):
    with req.app.db() as conn:
        return playlists.detail(conn, req.params["pid"], req.app.music_dir())


@route("PATCH", "/api/playlists/<int:pid>")
def rename(req):
    data = req.json()
    with req.app.db() as conn:
        playlists.rename(conn, req.params["pid"], data.get("name"))
        return {"playlist": playlists.playlist_json(conn, playlists.get_row(conn, req.params["pid"]))}


@route("DELETE", "/api/playlists/<int:pid>")
def delete(req):
    with req.app.db() as conn:
        playlists.delete(conn, req.params["pid"])
    return {"ok": True}


@route("POST", "/api/playlists/<int:pid>/tracks")
def add(req):
    ids = req.json().get("track_ids") or []
    if not isinstance(ids, list):
        raise HttpError(422, "track_ids doit être une liste.")
    with req.app.db() as conn:
        added = playlists.add_tracks(conn, req.params["pid"], ids)
        return {"added": added, "playlist": playlists.playlist_json(conn, playlists.get_row(conn, req.params["pid"]))}


@route("DELETE", "/api/playlists/<int:pid>/tracks/<int:track_id>")
def remove(req):
    with req.app.db() as conn:
        removed = playlists.remove_track(conn, req.params["pid"], req.params["track_id"])
    return {"removed": removed}


@route("PUT", "/api/playlists/<int:pid>/order")
def reorder(req):
    ids = req.json().get("track_ids")
    if not isinstance(ids, list):
        raise HttpError(422, "track_ids doit être une liste.")
    with req.app.db() as conn:
        playlists.reorder(conn, req.params["pid"], ids)
    return {"ok": True}


@route("POST", "/api/playlists/<int:pid>/image")
def set_image(req):
    """Corps brut d’une image (JPEG, PNG ou WebP, 8 Mo au plus) : la playlist prend cette image."""
    return playlists.set_image(req.app, req.params["pid"], req.body)


@route("DELETE", "/api/playlists/<int:pid>/image")
def clear_image(req):
    """Revient à la mosaïque des pochettes de la playlist."""
    return playlists.clear_image(req.app, req.params["pid"])
