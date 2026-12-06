"""Listening history and the playlist built from a period.

GET  /api/history?limit=50&before=<cursor> → {items, next_before}
POST /api/history/playlist {days, name?}   → {playlist_id, created, tracks}

`before` is opaque: pass the `next_before` of the previous page. A missing period of listens is
refused with a 422 (`period_empty`), never an empty playlist.
"""
from __future__ import annotations

from .. import history
from ..http import route


@route("GET", "/api/history")
def get(req):
    return history.listens(req.app, limit=req.q("limit") or history.DEFAULT_LIMIT,
                           before=req.q("before") or None)


@route("POST", "/api/history/playlist")
def make_playlist(req):
    data = req.json()
    days = data.get("days", 30)
    if days is None:
        days = 30
    return history.as_playlist(req.app, days=days, name=data.get("name"))
