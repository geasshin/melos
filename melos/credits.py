"""Les artistes principaux d’un album (schéma 20, C-49).

Un album de la bibliothèque n’a qu’un artiste en base, celui de ses titres. Le catalogue en donne
parfois plusieurs : REPLICA 2 a pour artistes principaux Hologram Lo’, son réalisateur, et
Huntrill, alors que tous ses titres sont crédités Hologram Lo’. Sans cette table, la fiche de
Huntrill ne reconnaît pas l’album et ses onze titres échappent à sa recherche et à son filtre.

Les crédits sont rangés par nom normalisé et identifiant Deezer (`album_credits`) ; la vue
`track_artists` en tire les titres de chaque artiste local. Trois chemins les écrivent : la page
d’un album (`library.album_tracklist`), la discographie d’un artiste quand elle reconnaît un album
rangé sous un autre (`follows.discography`), et une tâche de fond qui passe sur les albums jamais
lus, quelques-uns par minute (`sweep`). Aucun appel réseau ne se fait connexion ouverte.
"""
from __future__ import annotations

import logging
from typing import Any

from . import models
from .db import now_iso

log = logging.getLogger("melos.credits")

# Albums lus par passage de la tâche de fond : deux requêtes au plus par album (recherche, fiche),
# bien en dessous de la limite du catalogue (50 requêtes en 5 s).
SWEEP_BATCH = 5


def main_artists(data: dict | None) -> list[dict[str, Any]]:
    """Les artistes principaux d’une fiche d’album du catalogue, sans doublon, dans l’ordre reçu.

    Une fiche sans `contributors` (forme de liste, ancien cache) retombe sur son seul artiste."""
    if not data:
        return []
    people = list(data.get("contributors") or [])
    if not people and data.get("artist"):
        artist = data.get("artist")
        if isinstance(artist, dict):  # fiche brute : l'artiste reste un objet
            people = [{"id": artist.get("id"), "name": artist.get("name")}]
        else:
            people = [{"id": data.get("artist_id"), "name": artist}]
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for person in people:
        name = str((person or {}).get("name") or "").strip()
        key = models.name_key(name)
        if not key or key in seen:
            continue
        seen.add(key)
        deezer_id = person.get("id")
        out.append({"name": name, "name_key": key,
                    "deezer_id": int(deezer_id) if isinstance(deezer_id, int) else None})
    return out


def save(conn, album_id: int, data: dict | None) -> int:
    """Remplace les crédits d’un album par ceux de sa fiche, et date la lecture.

    Une fiche muette (aucun artiste) ne vide pas ce qu’on savait : seule la date bouge. Rend le
    nombre de crédits écrits."""
    album_id = int(album_id)
    people = main_artists(data)
    if people:
        conn.execute("DELETE FROM album_credits WHERE album_id = ?", (album_id,))
        conn.executemany(
            "INSERT OR IGNORE INTO album_credits (album_id, name, name_key, deezer_id, position) "
            "VALUES (?, ?, ?, ?, ?)",
            [(album_id, p["name"], p["name_key"], p["deezer_id"], index)
             for index, p in enumerate(people)])
    conn.execute("UPDATE albums SET credits_checked_at = ? WHERE id = ?", (now_iso(), album_id))
    return len(people)


def record(app, album_id: int, data: dict | None) -> int:
    """`save` dans sa propre connexion, pour un appelant qui vient de lire la fiche au catalogue."""
    if not data:
        return 0
    with app.db() as conn:
        exists = conn.execute("SELECT 1 FROM albums WHERE id = ?", (int(album_id),)).fetchone()
        if exists is None:  # l’album a disparu pendant l’appel réseau
            return 0
        return save(conn, album_id, data)


def credits_of(conn, album_id: int) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT name, name_key, deezer_id FROM album_credits WHERE album_id = ? "
                        "ORDER BY position, name_key", (int(album_id),)).fetchall()
    return [dict(row) for row in rows]


def sweep(app, limit: int = SWEEP_BATCH, client=None) -> dict[str, int]:
    """Lit au catalogue les crédits des albums jamais lus, `limit` par passage.

    Un album dont la fiche reste introuvable est daté quand même : on ne le recherche pas à chaque
    minute. Une panne réseau arrête le passage sans rien dater, l’album sera repris au suivant."""
    from .library import _match_deezer_album  # import tardif : library importe déjà ce module

    client = client if client is not None else getattr(app, "deezer", None)
    if client is None or not getattr(client, "enabled", True):
        return {"checked": 0, "found": 0}
    with app.db() as conn:
        rows = conn.execute(
            "SELECT al.id, al.title, al.deezer_id, ar.name AS artist FROM albums al "
            "JOIN artists ar ON ar.id = al.artist_id "
            "WHERE al.credits_checked_at IS NULL ORDER BY al.id LIMIT ?", (max(1, int(limit)),)).fetchall()
    checked = found = 0
    for row in rows:
        try:
            data = None
            deezer_id = row["deezer_id"]
            if deezer_id:
                data = client.album(int(deezer_id))
            else:
                found_id, data = _match_deezer_album(client, {"title": row["title"], "artist": row["artist"]})
                if found_id:
                    deezer_id = found_id
        except Exception as exc:  # noqa: BLE001 - réseau muet : on reprendra au prochain passage
            log.info("credits: catalogue muet pour l’album %s : %s", row["id"], exc)
            break
        with app.db() as conn:
            if conn.execute("SELECT 1 FROM albums WHERE id = ?", (row["id"],)).fetchone() is None:
                continue
            if data:
                save(conn, row["id"], data)
                if deezer_id and not row["deezer_id"]:
                    # Même rapprochement que la page d’album (`_match_deezer_album`) : on le retient
                    # pour qu’elle n’ait pas à le refaire.
                    conn.execute("UPDATE albums SET deezer_id = ? WHERE id = ? AND deezer_id IS NULL",
                                 (int(deezer_id), row["id"]))
                found += 1
            else:
                conn.execute("UPDATE albums SET credits_checked_at = ? WHERE id = ?",
                             (now_iso(), row["id"]))
        checked += 1
    return {"checked": checked, "found": found}
