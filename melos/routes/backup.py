"""OWNER: sauvegarde de la bibliothèque, sans les fichiers audio.

POST /api/backup            → écrit une archive datée, puis ne garde que les cinq dernières
GET  /api/backup            → liste les archives présentes
POST /api/backup/inspect    → lit le manifeste d’une archive sans rien restaurer
POST /api/backup/restore    → remet la bibliothèque à l’état d’une archive, après vérification

La restauration passe par `backup.verify` : manifeste, base, `PRAGMA integrity_check`, version
de schéma et pochettes sont contrôlés avant toute écriture. Une archive de sécurité de l’état
courant est écrite d’abord, et un téléchargement en cours fait refuser la restauration.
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


@route("POST", "/api/backup/restore")
def restore(req):
    data = req.json()
    name = str(data.get("name") or "").strip()
    if not name:
        raise HttpError(422, "Nom d’archive manquant.", "name_missing")
    try:
        return backup.restore(req.app, name)
    except backup.BackupError as exc:
        raise HttpError(exc.status, str(exc), exc.code) from exc

