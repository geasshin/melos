"""Smart playlist routes: the rule is stored, the tracks are computed on read."""
from __future__ import annotations

from .. import smart_playlists
from ..http import HttpError, route


@route("GET", "/api/smart-playlists")
def list_(req):
    with req.app.db() as conn:
        return {"items": smart_playlists.list_playlists(conn)}


@route("POST", "/api/smart-playlists")
def create(req):
    data = req.json()
    with req.app.db() as conn:
        return {"playlist": smart_playlists.create(conn, data.get("name"), data.get("rules"))}


@route("GET", "/api/smart-playlists/<int:pid>")
def detail(req):
    playlist = None
    with req.app.db() as conn:
        playlist = smart_playlists.get(conn, req.params["pid"])
    return {"playlist": playlist, "tracks": smart_playlists.tracks(req.app, req.params["pid"])}


@route("PATCH", "/api/smart-playlists/<int:pid>")
def update(req):
    data = req.json()
    has_name = "name" in data
    has_rules = "rules" in data
    if not has_name and not has_rules:
        raise HttpError(422, "Rien à modifier : envoie un nom ou des règles.", "nothing_to_update")
    with req.app.db() as conn:
        if has_rules:
            smart_playlists.set_rules(conn, req.params["pid"], data["rules"])
        if has_name:
            smart_playlists.rename(conn, req.params["pid"], data["name"])
        return {"playlist": smart_playlists.get(conn, req.params["pid"])}


@route("DELETE", "/api/smart-playlists/<int:pid>")
def delete(req):
    with req.app.db() as conn:
        smart_playlists.delete(conn, req.params["pid"])
    return {"ok": True}
