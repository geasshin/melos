"""Playlists: create, rename, delete, add, remove, reorder. The Radar playlist is a system playlist."""
from __future__ import annotations

import logging
import sqlite3
from typing import Any, Iterable

from . import covers
from .db import now_iso
from .http import HttpError
from .models import TRACK_COVER_SQL, cover_url, get_tracks

log = logging.getLogger("melos.playlists")

MAX_NAME = 120
# La liste système des fichiers venus d’un import (décision du 10 décembre 2026) : une entrée à part,
# en lecture seule, qui ne liste pas les titres retirés.
IMPORTS_KIND = "imports"


def _imports_stats(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(duration), 0) FROM tracks "
        "WHERE source = 'import' AND removed_at IS NULL").fetchone()


def _imports_covers(conn: sqlite3.Connection) -> list[str | None]:
    return [cover_url(c[0]) for c in conn.execute(
        f"""SELECT {TRACK_COVER_SQL} AS cover FROM tracks t
            LEFT JOIN albums al ON al.id = t.album_id
            WHERE t.source = 'import' AND t.removed_at IS NULL AND {TRACK_COVER_SQL} IS NOT NULL
            GROUP BY {TRACK_COVER_SQL}
            ORDER BY MAX(t.added_at) DESC LIMIT 4""").fetchall()]


def _clean_name(name: Any) -> str:
    name = str(name or "").strip()
    if not name:
        raise HttpError(422, "Donne un nom à la playlist.", "name_required")
    return name[:MAX_NAME]


def playlist_json(conn: sqlite3.Connection, r: sqlite3.Row | dict) -> dict[str, Any]:
    d = dict(r)
    if d["kind"] == IMPORTS_KIND:
        # « Importés » n’a pas de lignes à elle : son contenu est celui des fichiers venus d’un
        # import, du plus récent au plus ancien, et les titres retirés n’y figurent pas.
        cover_list = _imports_covers(conn)
        stats = _imports_stats(conn)
    else:
        # La mosaïque montre les quatre premiers albums entrés dans la playlist (G7) : l’ordre d’ajout fait
        # foi, la position départage un ajout groupé. Réordonner au glisser ne la rebat donc pas.
        cover_list = [cover_url(c[0]) for c in conn.execute(
            f"""SELECT {TRACK_COVER_SQL} AS cover
               FROM playlist_tracks pt JOIN tracks t ON t.id = pt.track_id
               LEFT JOIN albums al ON al.id = t.album_id
               WHERE pt.playlist_id = ? AND t.removed_at IS NULL AND {TRACK_COVER_SQL} IS NOT NULL
               GROUP BY {TRACK_COVER_SQL}
               ORDER BY MIN(pt.added_at), MIN(pt.position) LIMIT 4""", (d["id"],)).fetchall()]
        stats = conn.execute(
            """SELECT COUNT(*), COALESCE(SUM(t.duration), 0) FROM playlist_tracks pt
               JOIN tracks t ON t.id = pt.track_id
               WHERE pt.playlist_id = ? AND t.removed_at IS NULL""", (d["id"],)).fetchone()
    return {
        "id": d["id"],
        "name": d["name"],
        "kind": d["kind"],
        "description": d.get("description"),
        "image": cover_url(d.get("image")),
        "track_count": stats[0],
        "duration": stats[1],
        "covers": cover_list,
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
        "editable": d["kind"] == "user",
    }


def get_row(conn: sqlite3.Connection, playlist_id: int) -> dict:
    r = conn.execute("SELECT * FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
    if r is None:
        raise HttpError(404, "Playlist introuvable.", "playlist_not_found")
    return dict(r)


def list_playlists(conn: sqlite3.Connection, include_radar: bool = True) -> list[dict]:
    q = "SELECT * FROM playlists"
    if not include_radar:
        q += " WHERE kind IN ('user', 'imports')"
    # « Importés » d’abord, les playlists à soi ensuite, le Radar en dernier.
    q += (" ORDER BY CASE kind WHEN 'imports' THEN 0 WHEN 'radar' THEN 2 ELSE 1 END, "
          "updated_at DESC")
    items = [playlist_json(conn, r) for r in conn.execute(q).fetchall()]
    # Une liste système vide ne s’affiche pas : « Importés » apparaît avec le premier fichier importé.
    return [p for p in items if p["kind"] != IMPORTS_KIND or p["track_count"]]


def create(conn: sqlite3.Connection, name: str, track_ids: Iterable[int] = (), description: str | None = None) -> int:
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO playlists (name, kind, description, created_at, updated_at) VALUES (?, 'user', ?, ?, ?)",
        (_clean_name(name), description, ts, ts),
    )
    pid = int(cur.lastrowid)
    if track_ids:
        add_tracks(conn, pid, track_ids)
    return pid


def rename(conn: sqlite3.Connection, playlist_id: int, name: str) -> None:
    _editable(conn, playlist_id)
    conn.execute("UPDATE playlists SET name = ?, updated_at = ? WHERE id = ?", (_clean_name(name), now_iso(), playlist_id))


def delete(conn: sqlite3.Connection, playlist_id: int) -> None:
    _editable(conn, playlist_id)
    conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))


def add_tracks(conn: sqlite3.Connection, playlist_id: int, track_ids: Iterable[int],
               internal: bool = False) -> int:
    """Append tracks at the end, skipping those already present. Returns how many were added."""
    _editable(conn, playlist_id, internal)
    pos = conn.execute("SELECT COALESCE(MAX(position), -1) FROM playlist_tracks WHERE playlist_id = ?",
                       (playlist_id,)).fetchone()[0]
    added = 0
    ts = now_iso()
    for tid in track_ids:
        tid = int(tid)
        if conn.execute("SELECT 1 FROM tracks WHERE id = ?", (tid,)).fetchone() is None:
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO playlist_tracks (playlist_id, track_id, position, added_at) VALUES (?, ?, ?, ?)",
            (playlist_id, tid, pos + 1, ts),
        )
        if cur.rowcount:
            pos += 1
            added += 1
    if added:
        conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (ts, playlist_id))
    return added


def remove_track(conn: sqlite3.Connection, playlist_id: int, track_id: int,
                 internal: bool = False) -> bool:
    _editable(conn, playlist_id, internal)
    cur = conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?", (playlist_id, track_id))
    if cur.rowcount:
        _renumber(conn, playlist_id)
        conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (now_iso(), playlist_id))
    return bool(cur.rowcount)


def reorder(conn: sqlite3.Connection, playlist_id: int, track_ids: list[int],
            internal: bool = False) -> None:
    """Set the full order. The list must be a permutation of the playlist's tracks."""
    _editable(conn, playlist_id, internal)
    current = [r[0] for r in conn.execute(
        "SELECT track_id FROM playlist_tracks WHERE playlist_id = ? ORDER BY position", (playlist_id,)).fetchall()]
    wanted = [int(t) for t in track_ids]
    if sorted(current) != sorted(wanted) or len(set(wanted)) != len(wanted):
        raise HttpError(422, "L’ordre envoyé ne correspond pas aux morceaux de la playlist.", "order_mismatch")
    for index, tid in enumerate(wanted):
        conn.execute("UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?",
                     (index, playlist_id, tid))
    conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (now_iso(), playlist_id))


def _renumber(conn: sqlite3.Connection, playlist_id: int) -> None:
    ids = [r[0] for r in conn.execute(
        "SELECT track_id FROM playlist_tracks WHERE playlist_id = ? ORDER BY position", (playlist_id,)).fetchall()]
    for index, tid in enumerate(ids):
        conn.execute("UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?",
                     (index, playlist_id, tid))


def track_ids(conn: sqlite3.Connection, playlist_id: int) -> list[int]:
    """Les morceaux visibles de la playlist, dans l'ordre.

    Un titre retiré garde sa place en base mais sort de la liste : la Corbeille le rend, et il
    revient à son rang. Le compte et la mosaïque de `playlist_json` suivent la même règle.
    « Importés » n’a pas de rangs : son contenu est la requête des fichiers importés, du plus
    récent au plus ancien.
    """
    kind = conn.execute("SELECT kind FROM playlists WHERE id = ?", (int(playlist_id),)).fetchone()
    if kind is not None and kind["kind"] == IMPORTS_KIND:
        return [r[0] for r in conn.execute(
            "SELECT id FROM tracks WHERE source = 'import' AND removed_at IS NULL "
            "ORDER BY added_at DESC, id DESC").fetchall()]
    return [r[0] for r in conn.execute(
        "SELECT pt.track_id FROM playlist_tracks pt JOIN tracks t ON t.id = pt.track_id "
        "WHERE pt.playlist_id = ? AND t.removed_at IS NULL ORDER BY pt.position", (playlist_id,)).fetchall()]


def detail(conn: sqlite3.Connection, playlist_id: int, music_dir) -> dict:
    row = get_row(conn, playlist_id)
    return {"playlist": playlist_json(conn, row), "tracks": get_tracks(conn, track_ids(conn, playlist_id), music_dir)}


# ---------------------------------------------------------------- image

def _editable(conn: sqlite3.Connection, playlist_id: int, internal: bool = False) -> dict:
    """Une playlist à soi seulement : le Radar est géré par Melos, pas par l’utilisateur.

    `internal` marque les écritures que Melos fait lui-même dans sa propre playlist (la file de
    téléchargements y verse les sorties trouvées par le Radar) : elles ne sont pas un geste de
    l’utilisateur, et le verrou ne les concerne pas.
    """
    row = get_row(conn, playlist_id)
    if not internal and row["kind"] != "user":
        raise HttpError(409, "Cette playlist est gérée par Melos.", "playlist_locked")
    return row


def set_image(app, playlist_id: int, data: bytes | None) -> dict:
    """Image choisie pour une playlist (corps brut), enregistrée sous un nom d’empreinte.

    L’image n’est lue que dans le dossier des pochettes, comme les autres ; la playlist garde son
    `covers` (la mosaïque de ses pochettes) pour le client qui préfère la mosaïque au choix.
    """
    playlist_id = int(playlist_id)
    with app.db() as conn:
        _editable(conn, playlist_id)
    name = covers.save_upload(app.config.covers_dir, data)
    with app.db() as conn:
        conn.execute("UPDATE playlists SET image = ?, updated_at = ? WHERE id = ?",
                     (name, now_iso(), playlist_id))
        result = {"playlist": playlist_json(conn, get_row(conn, playlist_id))}
    log.info("image de la playlist %s : %s", playlist_id, name)
    return result


def clear_image(app, playlist_id: int) -> dict:
    """Retire l’image choisie : la playlist retrouve sa mosaïque de pochettes."""
    playlist_id = int(playlist_id)
    with app.db() as conn:
        _editable(conn, playlist_id)
        conn.execute("UPDATE playlists SET image = NULL, updated_at = ? WHERE id = ?",
                     (now_iso(), playlist_id))
        return {"playlist": playlist_json(conn, get_row(conn, playlist_id))}
