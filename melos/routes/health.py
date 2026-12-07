"""OWNER: lot « fichiers manquants ».

GET  /api/health/files                     → health.report {missing, orphans, counts}
POST /api/health/files/forget {track_ids}  → health.forget_missing
POST /api/tracks/<id>/relink {path}        → {"track": Track} (health.relink_track, A6)
POST /api/tracks/relink-folder {from, to}  → {"relinked", "missing"} (health.relink_folder, A6)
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


@route("POST", "/api/tracks/<int:track_id>/relink")
def relink(req):
    """Relie un morceau à son fichier déplacé : la ligne garde son id, ses likes et ses écoutes."""
    return {"track": health.relink_track(req.app, req.params["track_id"], req.json().get("path"))}


@route("POST", "/api/tracks/relink-folder")
def relink_folder(req):
    """Répare d’un coup un dossier renommé : from + fin du chemin devient to + fin du chemin."""
    data = req.json()
    return health.relink_folder(req.app, data.get("from"), data.get("to"))
