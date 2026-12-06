"""OWNER: lot « Spotify et réglages ».

GET   /api/settings                      → settings.get_settings
PATCH /api/settings   {music_dir?, radar_days?, spotify_client_id?, spotify_client_secret?}
POST  /api/settings/ytdlp/update         → {"job": state}
POST  /api/settings/restart              → {"ok": true}, then the server re-execs itself
"""
from __future__ import annotations

from .. import settings
from ..http import route


@route("GET", "/api/settings")
def get(req):
    return settings.get_settings(req.app)


@route("PATCH", "/api/settings")
def patch(req):
    return settings.update_settings(req.app, req.json())


@route("POST", "/api/settings/ytdlp/update")
def update_ytdlp(req):
    return {"job": settings.start_ytdlp_update(req.app)}


@route("POST", "/api/settings/restart")
def restart(req):
    settings.request_restart(req.app)
    return {"ok": True}
