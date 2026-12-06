"""OWNER: sauvegarde de la bibliothèque, sans les fichiers audio.

POST /api/backup            → écrit une archive datée, puis ne garde que les cinq dernières
GET  /api/backup            → liste les archives présentes
POST /api/backup/inspect    → lit le manifeste d’une archive sans rien restaurer

La restauration est volontairement absente : elle se fait à la main, hors application, en
remplaçant `melos.db` et `covers` par le contenu de l’archive. `inspect` refuse une archive
sans manifeste ou écrite dans un format inconnu, pour qu’on ne restaure pas n’importe quoi.
"""
from __future__ import annotations

from .. import backup
from ..http import HttpError, route


@route("POST", "/api/backup")
def create(req):
    archive = backup.export(req.app)
    manifest = backup.inspect(archive)
    backup.prune(req.app)
    return {"archive": str(archive), "size": archive.stat().st_size,
            "created_at": manifest["created_at"]}


@route("GET", "/api/backup")
def listing(req):
    return {"items": backup.listing(req.app)}


@route("POST", "/api/backup/inspect")
def inspect_archive(req):
    data = req.json()
    path = str(data.get("path") or "").strip()
    if not path:
        raise HttpError(422, "Chemin d’archive manquant.", "path_missing")
    try:
        return backup.inspect(path)
    except backup.BackupError as exc:
        raise HttpError(422, str(exc), "backup_invalid") from exc
