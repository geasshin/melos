"""Export d’une playlist, d’un album ou d’une liste de morceaux vers un autre logiciel.

Tout est rendu en mémoire : aucun fichier n’est écrit, rien ne quitte le Mac. Deux formats,
ceux que les lecteurs et les tableurs savent ouvrir :

- M3U8 (`#EXTM3U`, un `#EXTINF` avec la durée et l’interprète, puis le chemin absolu) ;
- CSV (une ligne par morceau : titre, artiste, album, année, durée, chemin).

Un morceau sans fichier sur le disque est sauté du M3U : un export qui pointe vers du vide
ne s’ouvre pas. Le CSV garde toutes les lignes, chemin compris, pour que la liste reste
fidèle même si un fichier a disparu.

Contract :

    m3u(app, kind, ident) -> str
        Texte M3U8 pour kind = "playlist" (ident = id), "album" (ident = id) ou
        "tracks" (ident = liste d’ids, ordre conservé).
    csv_playlist(app, playlist_id) -> str
        Texte CSV d’une playlist, une ligne par morceau.
    document(app, kind, ident, fmt) -> (filename, content_type, body)
        Même contenu, plus le nom de fichier propre et le type MIME, pour la pièce jointe.
"""
from __future__ import annotations

import csv
import io
import math
import os
import re
import sqlite3
import unicodedata
from typing import Any, Iterable, Sequence

from . import playlists
from .http import HttpError

M3U_TYPE = "audio/x-mpegurl; charset=utf-8"
CSV_TYPE = "text/csv; charset=utf-8"

FORMATS = {"m3u": (M3U_TYPE, ".m3u8"), "csv": (CSV_TYPE, ".csv")}

MAX_FILENAME = 80
_ID_CHUNK = 500

# Ce qui ne peut pas vivre dans une ligne de texte ou dans un nom de fichier.
_BREAKS = re.compile(r"[\x00-\x1f\x7f]+")
_UNSAFE_NAME = re.compile(r"[\\/:*?\"<>|\x00-\x1f\x7f]+")

_TRACK_COLUMNS = """
SELECT t.id, t.title, t.path, t.duration, t.year, t.disc_no, t.track_no,
       COALESCE(NULLIF(t.artist_credit, ''), ar.name) AS artist, al.title AS album
FROM tracks t
JOIN artists ar ON ar.id = t.artist_id
LEFT JOIN albums al ON al.id = t.album_id
"""


# ---------------------------------------------------------------- formats

def m3u(app, kind: str, ident: Any) -> str:
    """M3U8 text for a playlist, an album or a list of track ids."""
    return _m3u_text(_selection(app, kind, ident)[1])


def csv_playlist(app, playlist_id: int) -> str:
    """CSV text for a playlist: one line per track, in playlist order."""
    return _csv_text(_selection(app, "playlist", playlist_id)[1])


def document(app, kind: str, ident: Any, fmt: str) -> tuple[str, str, str]:
    """(file name, content type, body) for one export, ready to be served as an attachment."""
    fmt = str(fmt or "").lower()
    if fmt not in FORMATS:
        raise ValueError(f"unknown export format: {fmt!r}")
    name, tracks = _selection(app, kind, ident)
    content_type, extension = FORMATS[fmt]
    body = _m3u_text(tracks) if fmt == "m3u" else _csv_text(tracks)
    return filename(name, extension), content_type, body


def content_disposition(name: str) -> str:
    """`attachment` header value with an ASCII fallback and the UTF-8 name (RFC 5987)."""
    from urllib.parse import quote
    return f"attachment; filename=\"{_ascii_name(name)}\"; filename*=UTF-8''{quote(name, safe='')}"


def filename(name: str | None, extension: str) -> str:
    """A clean file name: no path separator, no control character, bounded length."""
    base = _UNSAFE_NAME.sub(" ", str(name or ""))
    base = " ".join(base.split()).strip(" .")
    if not base:
        base = "melos-export"
    return base[:MAX_FILENAME].rstrip(" .") + extension


def _ascii_name(name: str) -> str:
    folded = unicodedata.normalize("NFKD", str(name or ""))
    folded = folded.encode("ascii", "ignore").decode("ascii")
    folded = re.sub(r"[^A-Za-z0-9._ ()\-]+", "_", folded).strip(" ._")
    return folded or "melos-export"


def _m3u_text(tracks: Sequence[dict]) -> str:
    lines = ["#EXTM3U"]
    for track in tracks:
        path = _absolute_path(track.get("path"))
        if path is None:
            continue
        lines.append(f"#EXTINF:{_seconds(track.get('duration'))},{_label(track)}")
        lines.append(path)
    return "\n".join(lines) + "\n"


def _csv_text(tracks: Sequence[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    for track in tracks:
        duration = _seconds(track.get("duration"))
        writer.writerow([
            _one_line(track.get("title")),
            _one_line(track.get("artist")),
            _one_line(track.get("album")),
            "" if track.get("year") is None else str(track.get("year")),
            "" if duration < 0 else str(duration),
            _stored_path(track.get("path")),
        ])
    return buffer.getvalue()


def _label(track: dict) -> str:
    """`Artiste - Titre`, on one line: a comma or a dash in the title stays inside the field."""
    title = _one_line(track.get("title"))
    artist = _one_line(track.get("artist"))
    if artist and title:
        return f"{artist} - {title}"
    return artist or title or "Sans titre"


def _one_line(value: Any) -> str:
    text = "" if value is None else str(value)
    return _BREAKS.sub(" ", text).strip()


def _seconds(value: Any) -> int:
    """Whole seconds for #EXTINF, -1 when the duration is unknown (the M3U8 convention)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return -1
    if not math.isfinite(number) or number < 0:
        return -1
    return int(round(number))


def _absolute_path(value: Any) -> str | None:
    """Absolute path of an existing file, None when the track has none on disk."""
    path = _stored_path(value)
    return path if path and os.path.isfile(path) else None


def _stored_path(value: Any) -> str:
    """Absolute path as stored in the library, whether the file still exists or not."""
    if not value:
        return ""
    return os.path.abspath(os.path.expanduser(str(value)))


# ---------------------------------------------------------------- selection

def _selection(app, kind: str, ident: Any) -> tuple[str, list[dict]]:
    """(name shown in the file name, tracks in export order)."""
    kind = str(kind or "").strip().lower()
    if kind == "playlist":
        return _playlist(app, ident)
    if kind == "album":
        return _album(app, ident)
    if kind == "tracks":
        return "Melos", _by_ids(app, ident)
    raise ValueError(f"unknown export kind: {kind!r}")


def _playlist(app, playlist_id: Any) -> tuple[str, list[dict]]:
    with app.db() as conn:
        row = playlists.get_row(conn, int(playlist_id))
        tracks = _rows(conn, "WHERE pt.playlist_id = ?", [int(playlist_id)],
                       join="JOIN playlist_tracks pt ON pt.track_id = t.id",
                       order="pt.position ASC, t.id ASC")
    return row["name"], tracks


def _album(app, album_id: Any) -> tuple[str, list[dict]]:
    with app.db() as conn:
        row = conn.execute(
            "SELECT al.title, ar.name AS artist FROM albums al "
            "JOIN artists ar ON ar.id = al.artist_id WHERE al.id = ?", (int(album_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Album introuvable.", "album_not_found")
        tracks = _rows(conn, "WHERE t.album_id = ?", [int(album_id)],
                       order="COALESCE(t.disc_no, 0) ASC, COALESCE(t.track_no, 0) ASC, t.id ASC")
    name = f"{row['artist']} - {row['title']}" if row["artist"] else row["title"]
    return name, tracks


def _by_ids(app, ident: Any) -> list[dict]:
    if isinstance(ident, (int, str)):
        ident = [ident]
    ids = [int(value) for value in (ident or [])]
    if not ids:
        return []
    found: dict[int, dict] = {}
    with app.db() as conn:
        for start in range(0, len(ids), _ID_CHUNK):
            chunk = ids[start:start + _ID_CHUNK]
            placeholders = ", ".join("?" for _ in chunk)
            for row in _rows(conn, f"WHERE t.id IN ({placeholders})", chunk):
                found[row["id"]] = row
    return [found[i] for i in ids if i in found]


def _rows(conn: sqlite3.Connection, where: str, params: Iterable[Any], join: str = "",
          order: str = "t.id ASC") -> list[dict]:
    q = f"{_TRACK_COLUMNS} {join} {where} ORDER BY {order}"
    return [dict(row) for row in conn.execute(q, list(params)).fetchall()]
