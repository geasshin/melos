"""Musique gardée sur un appareil : tailles avant transfert, témoin de ce qui est gardé.

GET  /api/offline/library          → {"items": [Track + size], "bytes"}
POST /api/offline/tracks {ids}     → {"items": [Track + size], "missing": [id], "bytes"}   422 ids_invalid
GET  /api/offline/device?name=     → {"device": {...} | null}                               422 device_name_invalid
PUT  /api/offline/device {name, collections, track_count, bytes}
                                   → {"device": {...} | null}          422 device_invalid, device_name_invalid
"""
from __future__ import annotations

from .. import offline
from ..http import route


@route("GET", "/api/offline/library")
def library(req):
    return offline.library_items(req.app)


@route("POST", "/api/offline/tracks")
def tracks(req):
    return offline.sizes_for(req.app, offline.parse_ids(req.json().get("ids")))


@route("GET", "/api/offline/device")
def device(req):
    return {"device": offline.device_record(req.app, req.q("name"))}


@route("PUT", "/api/offline/device")
def save_device(req):
    return {"device": offline.save_device(req.app, req.json())}
