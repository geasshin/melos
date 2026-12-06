"""Le fichier d'un morceau correspond-il à la vidéo qui l'a produit ?

Le téléchargement étiquette le fichier avec les métadonnées *demandées*, jamais avec celles de la
vidéo. Une mauvaise sélection donne donc un titre juste sur un audio faux, et rien ne le signale
ensuite. Ce module refait le chemin inverse : il demande à YouTube Music ce que contient vraiment
l'identifiant enregistré, et compare titre, artiste et durée avec la ligne de bibliothèque.

Lecture seule : aucun fichier n'est touché, rien n'est corrigé automatiquement.
"""
from __future__ import annotations

import logging

from . import models, scoring

log = logging.getLogger(__name__)


def review(app, limit: int = 100, client=None) -> dict:
    """Contrôle jusqu'à `limit` morceaux et rend la liste de ceux qui ne concordent pas."""
    ytm = client if client is not None else app.ytm
    with app.db() as conn:
        rows = conn.execute("""
            SELECT t.id, t.title, ar.name AS artist, t.duration, t.yt_id
            FROM tracks t LEFT JOIN artists ar ON ar.id = t.artist_id
            WHERE t.yt_id IS NOT NULL AND t.yt_id <> ''
            ORDER BY t.id LIMIT ?
        """, (max(1, int(limit)),)).fetchall()
    checked = 0
    mismatches: list[dict] = []
    errors = 0
    for row in rows:
        try:
            video = ytm.video(row["yt_id"])
        except Exception as exc:  # noqa: BLE001 - une vidéo supprimée ne doit pas arrêter le contrôle
            errors += 1
            log.info("vérification impossible pour %s : %s", row["yt_id"], exc)
            continue
        checked += 1
        candidate = {"title": video.get("title"), "artist": video.get("author"),
                     "duration": video.get("duration")}
        if scoring.looks_like(candidate, row["title"], row["artist"], row["duration"]):
            continue
        mismatches.append({
            "track_id": row["id"], "title": row["title"], "artist": row["artist"],
            "duration": row["duration"], "yt_id": row["yt_id"],
            "video": video,
        })
    return {"checked": checked, "errors": errors, "mismatches": mismatches}
