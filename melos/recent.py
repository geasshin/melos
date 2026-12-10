"""What the home screen resumes: titles, albums, playlists and personal mixes listened to lately.

Décision d’Aurélien du 10 décembre 2026 : « Reprendre » est un seul flux, du plus récent au plus
ancien, où chaque carte dit son type. Le journal d’écoute retient donc dans quoi on écoutait
(`plays.context_kind`, `plays.context_id`, schéma 19) : un album, une playlist de l’utilisateur ou un
mix personnel. Les autres lectures (mix du jour, Radar, recherche, artiste, bibliothèque) n’ont pas de
contexte retenu, et leurs titres reviennent un par un, comme avant.

Une écoute appartient à une seule carte : celle de son contexte quand il est vivant, sinon celle de
son titre. Un album écouté du début à la fin donne donc une carte d’album, pas douze cartes de titres.

**Depuis le 10 décembre au soir, l’accueil ne demande que les contextes** (`contexts_only=True`) :
la page ne montre plus aucun titre, donc les cartes de titre n’ont plus à occuper ses douze places.
Sans ça, douze titres lancés depuis la bibliothèque cachaient l’album écouté un quart d’heure avant ;
constaté sur la bibliothèque d’Aurélien le 11 décembre. Le flux complet, titres compris, reste
disponible pour une autre surface.

La section « Albums écoutés récemment » se déduit, elle, des écoutes des titres de chaque album, quel
que soit le contexte : un album dont on a joué un titre depuis la recherche y entre aussi.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from . import models

# Les contextes que le journal retient, sous le nom que le lecteur leur donne (`player.playList`).
CONTEXT_KINDS = ("album", "playlist", "custom-mix")
# Le type d’une carte de « Reprendre », par contexte retenu.
ENTRY_KIND = {"album": "album", "playlist": "playlist", "custom-mix": "mix"}

RESUME_LIMIT = 12
ALBUMS_LIMIT = 8
# Les écoutes se lisent par pages : une longue écoute d’album n’en fait qu’une carte, il faut parfois
# remonter loin pour en trouver douze.
_PAGE = 200
_MAX_PAGES = 25


def _alive(conn: sqlite3.Connection, kind: str, item_id: int) -> bool:
    """A context is kept only while its album, user playlist or personal mix still exists."""
    if kind == "album":
        q = "SELECT 1 FROM albums WHERE id = ?"
    elif kind == "playlist":
        # Le Radar est une playlist du système : son contexte s’appelle `radar`, jamais retenu.
        q = "SELECT 1 FROM playlists WHERE id = ? AND kind = 'user'"
    elif kind == "custom-mix":
        q = "SELECT 1 FROM custom_mixes WHERE id = ?"
    else:
        return False
    return conn.execute(q, (int(item_id),)).fetchone() is not None


def play_context(conn: sqlite3.Connection, value: Any) -> tuple[str | None, int | None]:
    """The context to write with a play, from what the device sent (`{type, id}`), or none.

    Un contexte illisible, d’un autre type ou qui ne désigne plus rien ne fait jamais refuser
    l’écoute : elle s’écrit sans contexte, comme une écoute de passage.
    """
    if not isinstance(value, dict):
        return None, None
    kind = value.get("type")
    if kind not in CONTEXT_KINDS:
        return None, None
    try:
        item_id = int(value.get("id"))
    except (TypeError, ValueError):
        return None, None
    if item_id <= 0 or not _alive(conn, kind, item_id):
        return None, None
    return kind, item_id


def _album_cover(conn: sqlite3.Connection, album_id: int, stored: str | None) -> str | None:
    if stored:
        return models.cover_url(stored)
    row = conn.execute(
        "SELECT cover FROM tracks WHERE album_id = ? AND cover IS NOT NULL ORDER BY track_no, id LIMIT 1",
        (album_id,)).fetchone()
    return models.cover_url(row[0]) if row else None


def _album_row(conn: sqlite3.Connection, album_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT al.id, al.title, al.cover, al.artist_id, ar.name AS artist FROM albums al "
        "JOIN artists ar ON ar.id = al.artist_id WHERE al.id = ?", (album_id,)).fetchone()


def _entry(conn: sqlite3.Connection, kind: str, item_id: int, at: str, music_dir) -> dict | None:
    """One card of « Reprendre », or None when what it names is gone."""
    if kind == "track":
        track = models.get_track(conn, item_id, music_dir)
        # Un titre retiré de la bibliothèque sort de partout (décision du 10 décembre 2026).
        if track is None or track.get("removed_at"):
            return None
        href = (f"/album/{track['album_id']}" if track.get("album_id")
                else f"/artiste/{track['artist_id']}")
        return {"kind": "track", "id": item_id, "name": track["title"],
                "subtitle": track.get("artist_credit") or track.get("artist"),
                "cover": track.get("cover"), "covers": [], "href": href, "at": at, "track": track}
    if kind == "album":
        row = _album_row(conn, item_id)
        if row is None:
            return None
        return {"kind": "album", "id": item_id, "name": row["title"], "subtitle": row["artist"],
                "cover": _album_cover(conn, item_id, row["cover"]), "covers": [],
                "href": f"/album/{item_id}", "at": at}
    if kind == "playlist":
        row = conn.execute("SELECT * FROM playlists WHERE id = ? AND kind = 'user'", (item_id,)).fetchone()
        if row is None:
            return None
        from . import playlists  # import local : playlists lit models
        p = playlists.playlist_json(conn, row)
        count = p["track_count"]
        return {"kind": "playlist", "id": item_id, "name": p["name"],
                "subtitle": f"{count} titre" + ("s" if count > 1 else ""),
                "cover": p["image"], "covers": p["covers"], "href": f"/playlist/{item_id}", "at": at}
    if kind == "mix":
        row = conn.execute("SELECT * FROM custom_mixes WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            return None
        from . import custom_mixes  # import local : custom_mixes lit models
        from .scheduler import local_day
        # La même mosaïque que sa carte de « Mes mix » : photos des artistes, sinon pochettes du jour.
        day = local_day()
        summary = custom_mixes._summary(conn, row, day, models.get_tracks(
            conn, custom_mixes._selection(conn, item_id, day), music_dir))
        return {"kind": "mix", "id": item_id, "name": row["name"],
                "subtitle": ", ".join(a["name"] for a in summary["artists"]),
                "cover": summary["image"], "covers": summary["covers"], "pictures": summary["pictures"],
                "href": f"/mes-mix/{item_id}", "at": at}
    return None


def resume_entries(conn: sqlite3.Connection, music_dir=None, limit: int = RESUME_LIMIT,
                   contexts_only: bool = False) -> list[dict]:
    """The mixed « Reprendre » feed: newest first, one card per context or title, `limit` at most.

    `contexts_only` laisse les titres hors du flux : c’est ce que l’accueil demande depuis le
    10 décembre au soir, où aucun titre ne figure plus sur la page. Sans lui, douze titres écoutés
    depuis la bibliothèque prenaient les douze cartes et l’album écouté juste avant disparaissait.
    """
    out: list[dict] = []
    seen: set[tuple[str, int]] = set()
    for page in range(_MAX_PAGES):
        rows = conn.execute(
            "SELECT track_id, played_at, context_kind, context_id FROM plays "
            "ORDER BY played_at DESC, id DESC LIMIT ? OFFSET ?", (_PAGE, page * _PAGE)).fetchall()
        for r in rows:
            # La carte du contexte d’abord ; s’il n’existe plus, celle du titre.
            keys = []
            kind = ENTRY_KIND.get(r["context_kind"]) if r["context_id"] is not None else None
            if kind:
                keys.append((kind, int(r["context_id"])))
            if r["track_id"] is not None:
                keys.append(("track", int(r["track_id"])))
            for key in keys:
                if contexts_only and key[0] == "track":
                    continue
                if key in seen:
                    break  # déjà sur une carte plus récente
                seen.add(key)
                entry = _entry(conn, key[0], key[1], r["played_at"], music_dir)
                if entry is not None:
                    out.append(entry)
                    break
            if len(out) >= limit:
                return out
        if len(rows) < _PAGE:
            break
    return out


def recent_albums(conn: sqlite3.Connection, limit: int = ALBUMS_LIMIT) -> list[dict]:
    """Albums whose titles were played lately, newest first, even albums added long ago.

    Une écoute compte pour l’album de son titre ; une écoute dont le titre a été supprimé compte
    encore pour l’album dans lequel on l’écoutait, si le journal l’a retenu.
    """
    rows = conn.execute(
        """SELECT al.id, al.title, al.cover, al.artist_id, ar.name AS artist, MAX(p.played_at) AS at
           FROM plays p
           LEFT JOIN tracks t ON t.id = p.track_id
           JOIN albums al ON al.id = COALESCE(t.album_id,
                CASE WHEN p.context_kind = 'album' THEN p.context_id END)
           JOIN artists ar ON ar.id = al.artist_id
           GROUP BY al.id ORDER BY at DESC, al.id DESC LIMIT ?""", (int(limit),)).fetchall()
    return [{"id": r["id"], "name": r["title"], "artist": r["artist"], "artist_id": r["artist_id"],
             "cover": _album_cover(conn, r["id"], r["cover"]), "at": r["at"]} for r in rows]
