"""La Corbeille : les titres retirés de la bibliothèque, et leur sort au bout de trente jours.

Décision d'Aurélien du 10 décembre 2026. Retirer le like d'un titre ne l'efface pas : il quitte la
bibliothèque, les mix, la recherche et les playlists, et il attend ici. Récupérer le rallume avec ses
écoutes et ses places en playlist. Vider la corbeille, ou laisser passer les trente jours, efface la
ligne et ses écoutes ; le fichier d'un titre importé reste où il est, celui que Melos possède part à
la corbeille macOS, où le Finder peut encore le rendre.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db, models, trash

log = logging.getLogger("melos.retired")

# Trente jours, comme la rétention d'une écoute de passage : un seul délai à retenir.
RETIRED_DAYS = 30


def list_retired(app, days: int = RETIRED_DAYS) -> dict[str, Any]:
    """Les titres de la Corbeille, du plus récemment retiré au plus ancien, avec leur échéance.

    `days_left` compte les jours qui restent avant le balayage : 30 le jour du retrait, 1 la veille.
    """
    music_dir = app.music_dir()
    now = datetime.now(timezone.utc)
    with app.db() as conn:
        rows = conn.execute(
            models.TRACK_SELECT + " WHERE t.removed_at IS NOT NULL "
            "ORDER BY t.removed_at DESC, t.id DESC").fetchall()
        items = []
        for r in rows:
            track = models.track_json(r, music_dir)
            stamp = track.get("removed_at")
            try:
                when = datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                when = now
            left = days - (now - when).days
            items.append({**track, "days_left": max(0, left)})
        return {"items": items, "count": len(items), "days": days}


def _purge_one(conn, track_id: int, music_dir) -> dict[str, bool]:
    """Efface une ligne et ses écoutes, en confiant le fichier à la corbeille macOS s'il est à Melos.

    Une corbeille qui refuse lève : la ligne reste et repassera au prochain balayage, comme la
    rétention. Le fichier d'un titre importé n'est jamais touché.
    """
    r = conn.execute("SELECT id, path, managed FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if r is None:
        return {"deleted": False, "file_trashed": False}
    row = dict(r)
    file_trashed = False
    if models.can_delete_file(row, music_dir):
        trash.move_to_trash(row["path"])
        file_trashed = True
    # L'écoute part avec le titre : vider la corbeille, c'est effacer son passage dans Melos.
    conn.execute("DELETE FROM plays WHERE track_id = ?", (int(track_id),))
    conn.execute("UPDATE downloads SET track_id = NULL WHERE track_id = ?", (int(track_id),))
    conn.execute("DELETE FROM tracks WHERE id = ?", (int(track_id),))
    return {"deleted": True, "file_trashed": file_trashed}


def purge(app, days: int | None = None) -> dict[str, Any]:
    """Vide la Corbeille : tout ce qui a passé le délai, ou tout si `days` vaut 0."""
    music_dir = app.music_dir()
    with app.db() as conn:
        if days == 0:
            ids = [int(r[0]) for r in conn.execute(
                "SELECT id FROM tracks WHERE removed_at IS NOT NULL").fetchall()]
        else:
            limit = RETIRED_DAYS if days is None else int(days)
            cutoff = (datetime.now(timezone.utc) - timedelta(days=limit)).strftime("%Y-%m-%dT%H:%M:%SZ")
            ids = [int(r[0]) for r in conn.execute(
                "SELECT id FROM tracks WHERE removed_at IS NOT NULL AND removed_at < ?",
                (cutoff,)).fetchall()]
        deleted = 0
        trashed = 0
        for track_id in ids:
            try:
                result = _purge_one(conn, track_id, music_dir)
            except trash.TrashError as exc:
                log.warning("corbeille: %s", exc)
                continue
            if result["deleted"]:
                deleted += 1
            if result["file_trashed"]:
                trashed += 1
        if deleted:
            models.prune_orphans(conn)
        return {"deleted": deleted, "file_trashed": trashed}
