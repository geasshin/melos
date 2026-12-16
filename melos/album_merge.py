"""Un disque coupé en deux albums par un titre d’invité (C-50, 16 décembre 2026).

Un titre entre dans l’album de son propre artiste (`models.upsert_album` reçoit l’artiste du titre,
et la clé d’un album est l’artiste plus le titre). Un titre d’invité d’un album (« Erzulie
(Interlude) », crédité Pee Magnum, sur l’album de Luidji) crée donc un second album sous l’invité,
et la page de l’album principal l’affiche absent alors qu’il est là.

`merge_split` rattache ces titres à l’album principal, d’après la fiche du catalogue et rien
d’autre : l’album principal est celui dont l’artiste est l’artiste de la fiche (ou l’un de ses
artistes principaux), et un album d’invité ne le rejoint que si chacun de ses titres figure dans la
tracklist de la fiche (ISRC ou titre normalisé). Deux « Greatest Hits » de deux artistes ne se
touchent donc jamais. Seul `tracks.album_id` change : aucun fichier ne bouge, et l’album vidé
disparaît. Le titre garde son artiste, donc la fiche de l’invité le montre toujours.

Deux appelants : le téléchargeur, après chaque titre rangé dans un album (le doublon ne dure pas),
et une tâche de fond une fois par jour, qui répare l’existant. Aucun appel réseau connexion ouverte.
"""
from __future__ import annotations

import logging
from typing import Any

from . import credits, models

log = logging.getLogger("melos.album_merge")


def _split_titles(conn, title_key: str | None) -> list[str]:
    sql = "SELECT title_key FROM albums GROUP BY title_key HAVING COUNT(DISTINCT artist_id) > 1"
    params: list[Any] = []
    if title_key is not None:
        sql = ("SELECT title_key FROM albums WHERE title_key = ? GROUP BY title_key "
               "HAVING COUNT(DISTINCT artist_id) > 1")
        params = [title_key]
    return [r[0] for r in conn.execute(sql, params).fetchall()]


def _candidates(conn, title_key: str) -> list[dict]:
    rows = conn.execute(
        "SELECT al.id, al.title, al.deezer_id, al.liked, al.liked_at, ar.name AS artist, ar.name_key, "
        "ar.deezer_id AS artist_deezer_id FROM albums al JOIN artists ar ON ar.id = al.artist_id "
        "WHERE al.title_key = ? ORDER BY al.id", (title_key,)).fetchall()
    out = []
    for row in rows:
        album = dict(row)
        album["tracks"] = [dict(t) for t in conn.execute(
            "SELECT id, title, isrc FROM tracks WHERE album_id = ?", (album["id"],)).fetchall()]
        out.append(album)
    return out


def _fiche(client, albums: list[dict]) -> tuple[int | None, dict | None]:
    """La fiche du catalogue de ce disque : par l’identifiant déjà retenu, sinon par recherche."""
    from .library import _match_deezer_album  # import tardif : library importe ce module

    for album in albums:
        if album["deezer_id"]:
            data = client.album(int(album["deezer_id"]))
            if data:
                return int(album["deezer_id"]), data
    for album in albums:
        found_id, data = _match_deezer_album(client, {"title": album["title"], "artist": album["artist"]})
        if found_id and data:
            return int(found_id), data
    return None, None


def _owner(albums: list[dict], data: dict) -> dict | None:
    """L’album local qui appartient à l’artiste de la fiche ; à défaut, au seul artiste principal
    présent. Plusieurs prétendants égaux : personne, on ne tranche pas au hasard."""
    lead_key = models.name_key(data.get("artist") if not isinstance(data.get("artist"), dict)
                               else data["artist"].get("name"))
    lead_id = data.get("artist_id") if isinstance(data.get("artist_id"), int) else None
    for album in albums:
        if album["name_key"] == lead_key or (lead_id and album["artist_deezer_id"] == lead_id):
            return album
    people = credits.main_artists(data)
    keys = {p["name_key"] for p in people}
    ids = {p["deezer_id"] for p in people if p["deezer_id"]}
    owners = [a for a in albums if a["name_key"] in keys or (a["artist_deezer_id"] and a["artist_deezer_id"] in ids)]
    return owners[0] if len(owners) == 1 else None


def _in_tracklist(track: dict, data: dict) -> bool:
    isrcs = {str(t.get("isrc") or "").upper() for t in data.get("tracks") or [] if t.get("isrc")}
    titles = {models.name_key(t.get("title")) for t in data.get("tracks") or []}
    titles |= {models.name_key(t.get("title_short")) for t in data.get("tracks") or [] if t.get("title_short")}
    if track.get("isrc") and str(track["isrc"]).upper() in isrcs:
        return True
    return models.name_key(track.get("title")) in titles


def merge_split(app, title_key: str | None = None, client=None) -> dict[str, int]:
    """Rattache à leur album principal les titres rangés dans un album d’invité. Rend le compte des
    albums rattachés et des titres déplacés. `title_key` limite la passe à un disque."""
    client = client if client is not None else getattr(app, "deezer", None)
    if client is None or not getattr(client, "enabled", True):
        return {"albums": 0, "tracks": 0}
    with app.db() as conn:
        titles = _split_titles(conn, title_key)
        groups = {key: _candidates(conn, key) for key in titles}

    merged = moved = 0
    for key, albums in groups.items():
        try:
            deezer_id, data = _fiche(client, albums)
        except Exception as exc:  # noqa: BLE001 - catalogue muet : la passe suivante reprendra
            log.info("album_merge: catalogue muet pour « %s » : %s", key, exc)
            continue
        if not data or not data.get("tracks"):
            continue
        owner = _owner(albums, data)
        if owner is None:
            continue
        guests = [a for a in albums if a["id"] != owner["id"] and a["tracks"]
                  and all(_in_tracklist(t, data) for t in a["tracks"])]
        if not guests:
            continue
        with app.db() as conn:
            for guest in guests:
                # Relu dans la transaction : un titre arrivé pendant l’appel réseau doit aussi être
                # dans la tracklist, sinon l’album d’invité reste tel quel.
                now = [dict(t) for t in conn.execute(
                    "SELECT id, title, isrc FROM tracks WHERE album_id = ?", (guest["id"],)).fetchall()]
                if not now or not all(_in_tracklist(t, data) for t in now):
                    continue
                conn.execute("UPDATE tracks SET album_id = ? WHERE album_id = ?", (owner["id"], guest["id"]))
                if guest["liked"]:
                    conn.execute("UPDATE albums SET liked = 1, liked_at = COALESCE(liked_at, ?) "
                                 "WHERE id = ? AND liked = 0", (guest["liked_at"], owner["id"]))
                conn.execute("DELETE FROM albums WHERE id = ?", (guest["id"],))
                merged += 1
                moved += len(now)
                log.info("album_merge: « %s » de %s rejoint l’album de %s (%d titre(s))",
                         guest["title"], guest["artist"], owner["artist"], len(now))
            if deezer_id:
                conn.execute("UPDATE albums SET deezer_id = ? WHERE id = ? AND deezer_id IS NULL",
                             (deezer_id, owner["id"]))
            credits.save(conn, owner["id"], data)
    return {"albums": merged, "tracks": moved}
