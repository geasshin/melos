"""OWNER: lot « fichiers manquants ».

GET  /api/health/files                     → health.report {missing, orphans, counts}
POST /api/health/files/forget {track_ids}  → health.forget_missing
"""
from __future__ import annotations

from .. import health
from ..http import route


@route("GET", "/api/health/files")
def files(req):
    return health.report(req.app)


@route("POST", "/api/health/files/forget")
def forget(req):
    return health.forget_missing(req.app, req.json().get("track_ids"))
