"""Les morceaux que la route de téléchargement ne sait pas servir.

YouTube Music n'a pas tout : certains titres n'y existent qu'en envois d'utilisateurs tronqués, ou
pas du tout. Une fois le constat fait, on le retient pour ne plus proposer la lecture d'un morceau
qu'on sait introuvable, et pour que la ligne s'affiche grisée au lieu de mentir.

Le constat se pose uniquement quand la recherche ne ramène aucune version du morceau, jamais quand
elle en ramène une que le score refuse : un clip officiel plus long que la piste d'album est le même
morceau et doit être servi.

L'absence n'est pas éternelle, et les résultats d'une même recherche bougent d'un appel à l'autre :
« La misère est si belle » (PNL) est revenue dans une recherche et pas dans la suivante. Le constat
expire donc après `TTL_DAYS` jours, et une nouvelle tentative le rafraîchit.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from . import models
from .db import now_iso

log = logging.getLogger("melos.availability")

TTL_DAYS = 7


def _cutoff() -> str:
    # Même forme que now_iso (« …Z ») : la comparaison avec checked_at est lexicographique.
    return (datetime.now(timezone.utc) - timedelta(days=TTL_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")


def remember(conn: sqlite3.Connection, title: str | None, artist: str | None,
             reference_duration: float | None = None) -> None:
    """Retient qu'aucune version vérifiable n'existe pour ce couple titre/artiste."""
    title_key = models.name_key(title)
    if not title_key:
        return
    conn.execute(
        "INSERT INTO unavailable_tracks (title_key, artist_key, reference_duration, checked_at) "
        "VALUES (?, ?, ?, ?) ON CONFLICT(title_key, artist_key) DO UPDATE SET "
        "reference_duration = excluded.reference_duration, checked_at = excluded.checked_at",
        (title_key, models.name_key(artist), float(reference_duration) if reference_duration else None,
         now_iso()),
    )
    conn.execute("DELETE FROM unavailable_tracks WHERE checked_at < ?", (_cutoff(),))
    conn.commit()


def known(conn: sqlite3.Connection, title: str | None, artist: str | None) -> bool | None:
    """False quand on sait la version introuvable, None quand on ne sait pas encore."""
    title_key = models.name_key(title)
    if not title_key:
        return None
    row = conn.execute(
        "SELECT checked_at FROM unavailable_tracks WHERE title_key = ? AND artist_key = ?",
        (title_key, models.name_key(artist))).fetchone()
    if row is None or (row["checked_at"] or "") < _cutoff():
        return None
    return False


def forget(app, title: str | None, artist: str | None) -> None:
    """Oublie un constat, par exemple quand un fichier est arrivé par une autre route."""
    with app.db() as conn:
        conn.execute("DELETE FROM unavailable_tracks WHERE title_key = ? AND artist_key = ?",
                     (models.name_key(title), models.name_key(artist)))
        conn.commit()
