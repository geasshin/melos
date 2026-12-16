"""Shared data layer: keys, upserts, JSON shapes and track queries.

Every module that returns tracks, albums or artists to the client goes through
the serializers here, so the client sees one shape everywhere (see docs/contrat.md).
"""
from __future__ import annotations

import os
import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any, Iterable

from . import trash
from .db import now_iso
from .loudness import gain

UNKNOWN_ARTIST = "Artiste inconnu"


def name_key(text: str | None) -> str:
    """Stable identity key for artists and albums: casefold, no accents, single spaces."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", text)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.casefold().replace("&", " and ")
    s = re.sub(r"[^\w]+", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def cover_url(name: str | None) -> str | None:
    return f"/media/covers/{name}" if name else None


def image_proxy_url(url: str | None) -> str | None:
    """Remote images always go through the Mac (/api/image), never straight from the client."""
    if not url:
        return None
    from urllib.parse import quote
    return "/api/image?u=" + quote(url, safe="")


def image_raw_url(url: str | None) -> str | None:
    """L'adresse d'origine d'une image, que le client la renvoie nue ou déjà passée par le proxy.

    Les adresses d'image sont proxifiées au rendu (artist_json applique image_proxy_url) : stocker
    une adresse proxifiée la ferait proxifier deux fois, et l'image ne s'afficherait plus.
    """
    value = str(url or "").strip()
    if not value:
        return None
    if value.startswith("/api/image?u="):
        from urllib.parse import parse_qs, unquote, urlparse
        query = parse_qs(urlparse(value).query)
        inner = (query.get("u") or [""])[0]
        return unquote(inner) or None
    return value


# ---------------------------------------------------------------- upserts

def upsert_artist(conn: sqlite3.Connection, name: str | None) -> int:
    name = (name or "").strip() or UNKNOWN_ARTIST
    key = name_key(name) or name_key(UNKNOWN_ARTIST)
    r = conn.execute("SELECT id FROM artists WHERE name_key = ?", (key,)).fetchone()
    if r:
        return int(r[0])
    cur = conn.execute(
        "INSERT INTO artists (name, name_key, created_at) VALUES (?, ?, ?)", (name, key, now_iso())
    )
    return int(cur.lastrowid)


def upsert_album(conn: sqlite3.Connection, title: str | None, artist_id: int,
                 year: int | None = None, cover: str | None = None) -> int | None:
    title = (title or "").strip()
    if not title:
        return None
    key = name_key(title)
    r = conn.execute(
        "SELECT id, year, cover FROM albums WHERE artist_id = ? AND title_key = ?", (artist_id, key)
    ).fetchone()
    if r:
        album_id = int(r["id"])
        if (year and not r["year"]) or (cover and not r["cover"]):
            conn.execute(
                "UPDATE albums SET year = COALESCE(year, ?), cover = COALESCE(cover, ?) WHERE id = ?",
                (year, cover, album_id),
            )
        return album_id
    cur = conn.execute(
        "INSERT INTO albums (title, title_key, artist_id, year, cover, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (title, key, artist_id, year, cover, now_iso()),
    )
    return int(cur.lastrowid)


TRACK_FIELDS = (
    "title", "artist_id", "artist_credit", "album_id", "track_no", "disc_no", "year", "duration",
    "path", "size", "mime", "cover", "source", "managed", "yt_id", "isrc", "deezer_id", "mtime",
)


def _file_changed(existing: sqlite3.Row, data: dict[str, Any]) -> bool:
    """Le fichier a-t-il changé depuis la ligne en base ? Taille ou date, comme l’import.

    Un appelant peut ne pas donner `size`/`mtime` (une édition de métadonnées, par exemple) :
    silence vaut « inchangé », jamais « changé ».
    """
    size = data.get("size")
    if size is not None and existing["size"] is not None and int(size) != int(existing["size"]):
        return True
    mtime = data.get("mtime")
    if mtime is not None and existing["mtime"] is not None:
        return abs(float(mtime) - float(existing["mtime"])) >= 1e-6
    return False


def save_track(conn: sqlite3.Connection, fields: dict[str, Any]) -> tuple[int, bool]:
    """Insert a track, or update the row that already owns this path. Returns (id, created)."""
    data = {k: fields.get(k) for k in TRACK_FIELDS if k in fields}
    if not data.get("path"):
        raise ValueError("track path is required")
    if not data.get("title"):
        data["title"] = Path(data["path"]).stem
    existing = conn.execute("SELECT id, size, mtime FROM tracks WHERE path = ?",
                            (data["path"],)).fetchone()
    if existing:
        track_id = int(existing["id"])
        cols = [k for k in data if k != "path"]
        if cols:
            conn.execute(
                f"UPDATE tracks SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?",
                [data[c] for c in cols] + [track_id],
            )
        # Réimporter un fichier retiré le rallume : la ligne garde ses écoutes et ses playlists.
        conn.execute("UPDATE tracks SET removed_at = NULL, liked = 1, "
                     "liked_at = COALESCE(liked_at, ?) WHERE id = ? AND removed_at IS NOT NULL",
                     (now_iso(), track_id))
        if _file_changed(existing, data):
            # Un fichier remplacé (re-téléchargé, ré-encodé) n’a plus le niveau sonore de l’ancien :
            # la mesure repart, sinon le gain resterait celui du fichier d’avant.
            conn.execute("UPDATE tracks SET loudness = NULL, loudness_at = NULL WHERE id = ?",
                         (track_id,))
        return track_id, False
    data.setdefault("source", "import")
    data.setdefault("managed", 0)
    # Un fichier importé entre dans la bibliothèque aimé : la bibliothèque se lit par les likes.
    # Un téléchargement, lui, porte son propre like (`downloads.liked`, voir dlqueue.job_liked) :
    # une écoute de passage reste liked = 0, le modèle ne le devine pas.
    if data["source"] == "import":
        data.setdefault("liked", 1)
    data["added_at"] = fields.get("added_at") or now_iso()
    # Un import arrive aimé : il porte aussi la date de ce like, qui sert à ordonner les titres
    # aimés et à distinguer « jamais aimé » de « retiré de la bibliothèque ».
    if data.get("liked") and not fields.get("liked_at"):
        data["liked_at"] = now_iso()
    cols = list(data)
    cur = conn.execute(
        f"INSERT INTO tracks ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
        [data[c] for c in cols],
    )
    return int(cur.lastrowid), True


def prune_orphans(conn: sqlite3.Connection) -> None:
    """Remove albums and artists left without any track (liked artists are kept).

    Un artiste d’un mix personnalisé est épargné comme un artiste suivi : sans lui, supprimer son
    dernier titre le retirerait en silence de chaque mix où il figurait, et un retéléchargement ne
    l’y remettrait pas.
    """
    conn.execute("DELETE FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks WHERE album_id IS NOT NULL)")
    conn.execute(
        "DELETE FROM artists WHERE id NOT IN (SELECT DISTINCT artist_id FROM tracks) "
        "AND id NOT IN (SELECT artist_id FROM albums) "
        "AND COALESCE(liked, 0) = 0 "
        "AND id NOT IN (SELECT artist_id FROM custom_mix_artists)"
    )


_ALBUM_CHOICES = "SELECT liked, liked_at, cover, cover_locked, year, deezer_id FROM albums WHERE id = ?"


def absorb_album(conn: sqlite3.Connection, source_id: int, target_id: int) -> None:
    """Avant que la fiche `source_id` disparaisse dans `target_id`, `target_id` prend ce qui lui manque.

    Le like de l’une ou l’autre reste, avec sa date ; une pochette choisie à la main
    (`cover_locked`) l’emporte sur une pochette automatique ; l’année et l’identifiant du catalogue
    complètent ceux qui manquent. Ce que `target_id` avait déjà ne change pas. Les titres et la
    ligne `source_id` restent à la charge de l’appelant.
    """
    if int(source_id) == int(target_id):
        return
    src = conn.execute(_ALBUM_CHOICES, (int(source_id),)).fetchone()
    dst = conn.execute(_ALBUM_CHOICES, (int(target_id),)).fetchone()
    if src is None or dst is None:
        return
    # Les écoutes faites dans l’album qui s’efface restent des écoutes de l’album qui le reçoit
    # (« Reprendre », schéma 19) : sans ça, le déclencheur de suppression les détacherait.
    conn.execute("UPDATE plays SET context_id = ? WHERE context_kind = 'album' AND context_id = ?",
                 (int(target_id), int(source_id)))
    values: dict[str, Any] = {}
    if src["liked"] and not dst["liked"]:
        values["liked"] = 1
        values["liked_at"] = src["liked_at"] or dst["liked_at"]
    if src["cover"] and (not dst["cover"] or (src["cover_locked"] and not dst["cover_locked"])):
        values["cover"] = src["cover"]
        values["cover_locked"] = int(bool(src["cover_locked"]))
    if dst["year"] is None and src["year"] is not None:
        values["year"] = src["year"]
    if dst["deezer_id"] is None and src["deezer_id"] is not None:
        values["deezer_id"] = src["deezer_id"]
    if values:
        conn.execute(f"UPDATE albums SET {', '.join(f'{col} = ?' for col in values)} WHERE id = ?",
                     [*values.values(), int(target_id)])


# ---------------------------------------------------------------- reading

# La pochette d’un titre : la sienne, sinon celle de son album ; mais une pochette choisie à la main
# pour l’album (`cover_locked`) l’emporte, sinon un titre arrivé après le choix (import, téléchargement)
# garderait sa propre image. Requiert les alias `t` (tracks) et `al` (albums, LEFT JOIN).
TRACK_COVER_SQL = ("CASE WHEN al.cover_locked = 1 AND al.cover IS NOT NULL THEN al.cover "
                   "ELSE COALESCE(t.cover, al.cover) END")

TRACK_SELECT = """
SELECT t.id, t.title, t.artist_id, ar.name AS artist, t.artist_credit, t.album_id, al.title AS album,
       t.track_no, t.disc_no, COALESCE(t.year, al.year) AS year, t.duration, t.path, t.size, t.mime,
       """ + TRACK_COVER_SQL + """ AS cover, t.source, t.managed, t.yt_id, t.isrc, t.liked, t.liked_at, t.muted,
       t.removed_at,
       t.play_count, t.last_played_at, t.added_at, t.loudness
FROM tracks t
JOIN artists ar ON ar.id = t.artist_id
LEFT JOIN albums al ON al.id = t.album_id
"""


def track_json(r: sqlite3.Row | dict, music_dir: Path | str | None = None) -> dict[str, Any]:
    d = dict(r)
    deletable = bool(d.get("managed")) or (music_dir is not None and is_inside(d.get("path"), music_dir))
    return {
        "id": d["id"],
        "title": d["title"],
        "artist": d.get("artist"),
        "artist_id": d.get("artist_id"),
        "artist_credit": d.get("artist_credit") or d.get("artist"),
        "album": d.get("album"),
        "album_id": d.get("album_id"),
        "track_no": d.get("track_no"),
        "disc_no": d.get("disc_no"),
        "year": d.get("year"),
        "duration": d.get("duration"),
        "cover": cover_url(d.get("cover")),
        "liked": bool(d.get("liked")),
        "muted": bool(d.get("muted")),
        "removed_at": d.get("removed_at"),
        "source": d.get("source"),
        "yt_id": d.get("yt_id"),
        "play_count": d.get("play_count") or 0,
        "added_at": d.get("added_at"),
        "last_played_at": d.get("last_played_at"),
        "stream": f"/api/stream/{d['id']}",
        "deletable": deletable,
        # Gain de nivèlement (décision A10) : le serveur rend toujours le niveau mesuré, le client
        # décide de l’appliquer ou non selon le réglage. 1.0 quand le titre n’est pas mesuré.
        "gain": gain(d.get("loudness")),
    }


def get_track(conn: sqlite3.Connection, track_id: int, music_dir: Path | str | None = None) -> dict | None:
    r = conn.execute(TRACK_SELECT + " WHERE t.id = ?", (track_id,)).fetchone()
    return track_json(r, music_dir) if r else None


def get_tracks(conn: sqlite3.Connection, ids: Iterable[int], music_dir: Path | str | None = None) -> list[dict]:
    """Tracks for these ids, in the given order. Missing ids are skipped silently.

    A play whose track was deleted keeps a NULL track_id (its listen survives for the yearly
    recap): such ids are skipped here, once, instead of in every caller."""
    ids = [int(i) for i in ids if i is not None]
    if not ids:
        return []
    found: dict[int, dict] = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        q = TRACK_SELECT + f" WHERE t.id IN ({', '.join('?' for _ in chunk)})"
        for r in conn.execute(q, chunk).fetchall():
            found[r["id"]] = track_json(r, music_dir)
    return [found[i] for i in ids if i in found]


def query_tracks(conn: sqlite3.Connection, where: str = "", params: Iterable[Any] = (),
                 order: str = "t.added_at DESC", limit: int | None = None, offset: int = 0,
                 music_dir: Path | str | None = None) -> list[dict]:
    q = TRACK_SELECT + (f" WHERE {where}" if where else "") + f" ORDER BY {order}"
    params = list(params)
    if limit is not None:
        q += " LIMIT ? OFFSET ?"
        params += [int(limit), int(offset)]
    return [track_json(r, music_dir) for r in conn.execute(q, params).fetchall()]


ALBUM_SELECT = """
SELECT al.id, al.title, al.artist_id, ar.name AS artist, al.year, al.cover, al.created_at,
       al.liked, al.liked_at,
       COUNT(CASE WHEN t.removed_at IS NULL THEN t.id END) AS track_count,
       COALESCE(SUM(CASE WHEN t.removed_at IS NULL THEN t.duration END), 0) AS duration,
       MAX(t.added_at) AS last_added_at
FROM albums al
JOIN artists ar ON ar.id = al.artist_id
JOIN tracks t ON t.album_id = al.id
"""
# La bibliothèque liste les albums aimés : "WHERE al.liked = 1". Aimer un morceau n'y ajoute plus son
# album. Les compteurs portent sur les titres présents, aimés ou non, puisque l'album se lit entier.


def album_json(r: sqlite3.Row | dict) -> dict[str, Any]:
    d = dict(r)
    return {
        "id": d["id"],
        "title": d["title"],
        "artist": d.get("artist"),
        "artist_id": d.get("artist_id"),
        "year": d.get("year"),
        "cover": cover_url(d.get("cover")),
        "cover_raw": d.get("cover") or None,
        "liked": bool(d.get("liked")),
        "liked_at": d.get("liked_at"),
        "track_count": d.get("track_count") or 0,
        "duration": d.get("duration") or 0,
        "added_at": d.get("last_added_at") or d.get("created_at"),
    }


ARTIST_SELECT = """
SELECT ar.id, ar.name, ar.image_url, ar.deezer_id,
       COUNT(CASE WHEN t.removed_at IS NULL THEN t.id END) AS track_count,
       COUNT(DISTINCT CASE WHEN t.removed_at IS NULL THEN t.album_id END) AS album_count,
       (SELECT COALESCE(al2.cover, t2.cover) FROM tracks t2 LEFT JOIN albums al2 ON al2.id = t2.album_id
         WHERE t2.artist_id = ar.id AND COALESCE(al2.cover, t2.cover) IS NOT NULL
         ORDER BY t2.added_at DESC LIMIT 1) AS cover,
       ar.liked, ar.liked_at,
       MAX(t.added_at) AS last_added_at
FROM artists ar
JOIN track_artists ta ON ta.artist_id = ar.id JOIN tracks t ON t.id = ta.track_id
"""
# Les titres d’un artiste passent par la vue `track_artists` (schéma 20, C-49) : les siens, plus ceux
# des albums dont il est un artiste principal. Ses compteurs disent donc 25 titres pour Huntrill, pas
# les 14 qui portent son nom.
_ARTIST_JOIN = "JOIN track_artists ta ON ta.artist_id = ar.id JOIN tracks t ON t.id = ta.track_id"
# Same liked = 1 rule as ALBUM_SELECT for the artist lists. artist_detail uses the loose join below:
# its fiche must also open for an artist that has no track yet.
ARTIST_SELECT_WITHOUT_TRACKS = ARTIST_SELECT.replace(
    _ARTIST_JOIN, "LEFT JOIN track_artists ta ON ta.artist_id = ar.id LEFT JOIN tracks t ON t.id = ta.track_id")
# Les artistes de la bibliothèque : ceux qui ont un titre aimé, et ceux qu’on a aimés eux-mêmes,
# même sans aucun titre (schéma 16). Les compteurs ne portent que sur les titres aimés. À compléter
# par `GROUP BY ar.id HAVING <LIBRARY_ARTIST_HAVING>`.
ARTIST_SELECT_LIBRARY = ARTIST_SELECT.replace(
    _ARTIST_JOIN,
    "LEFT JOIN track_artists ta ON ta.artist_id = ar.id LEFT JOIN tracks t ON t.id = ta.track_id AND t.liked = 1")
# Filtre « titres de cet artiste » (un paramètre : l’artiste), pour une requête sur `tracks t`.
TRACK_OF_ARTIST = "t.id IN (SELECT track_id FROM track_artists WHERE artist_id = ?)"
# Filtre « albums de cet artiste » (deux paramètres, l’artiste deux fois), pour `albums al` : ceux
# qui sont rangés sous lui, et ceux dont il est un artiste principal.
ALBUM_OF_ARTIST = (
    "(al.artist_id = ? OR al.id IN (SELECT c.album_id FROM album_credits c JOIN artists x ON x.id = ? "
    "WHERE x.name_key = c.name_key OR (c.deezer_id IS NOT NULL AND x.deezer_id = c.deezer_id)))")
LIBRARY_ARTIST_HAVING = "(COUNT(t.id) > 0 OR ar.liked = 1)"


def artist_json(r: sqlite3.Row | dict) -> dict[str, Any]:
    d = dict(r)
    image = image_proxy_url(d.get("image_url")) if d.get("image_url") else cover_url(d.get("cover"))
    return {
        "id": d["id"],
        "name": d["name"],
        "image": image,
        "cover": cover_url(d.get("cover")),
        "cover_raw": d.get("cover") or None,
        "track_count": d.get("track_count") or 0,
        "album_count": d.get("album_count") or 0,
        "liked": bool(d.get("liked")),
        "liked_at": d.get("liked_at"),
        "deezer_id": d.get("deezer_id"),
    }


# ---------------------------------------------------------------- files

def is_inside(path: str | os.PathLike | None, root: str | os.PathLike | None) -> bool:
    if not path or not root:
        return False
    try:
        p = os.path.realpath(path)
        r = os.path.realpath(root)
    except OSError:
        return False
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


def can_delete_file(track: dict, music_dir: Path | str) -> bool:
    """A file may be deleted only if Melos created it or it lives in the music folder."""
    return bool(track.get("managed")) or is_inside(track.get("path"), music_dir)


def delete_track(conn: sqlite3.Connection, track_id: int, music_dir: Path | str,
                 delete_file: bool) -> dict[str, Any]:
    """Remove a track from the library; move its file to the Mac's Trash when allowed and asked.

    Le fichier ne s’efface jamais : `trash.move_to_trash` le confie au Finder. Si la corbeille
    refuse, `trash.TrashError` remonte avant toute écriture en base : la ligne reste.
    """
    r = conn.execute("SELECT id, path, managed FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if r is None:
        return {"deleted": False, "file_deleted": False}
    track = dict(r)
    file_deleted = False
    if delete_file and can_delete_file(track, music_dir):
        trash.move_to_trash(track["path"])
        file_deleted = True
    conn.execute("UPDATE downloads SET track_id = NULL WHERE track_id = ?", (track_id,))
    conn.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
    prune_orphans(conn)
    return {"deleted": True, "file_deleted": file_deleted}
