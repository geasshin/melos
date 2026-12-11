"""The download queue as data: creating jobs, finding what is already in the library.

The worker thread that executes jobs lives in downloader.py. Any module that wants
a track downloaded (search, Spotify import, radar, album) creates a row here, then
calls `app.wake_downloader()`.

Job status: queued → searching → downloading → processing → done
            any → error | choice (needs a human pick) | cancelled
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .db import now_iso
from .models import get_track, name_key

ACTIVE = ("queued", "searching", "downloading", "processing")
SOURCES = ("search", "spotify", "radar", "album")

# Un job de passage (une écoute depuis la recherche, une suggestion du radar) n'entre pas dans la
# bibliothèque : il ne rejoint les titres aimés que si l'utilisateur l'aime. Un album, un import
# Spotify ou une playlist sont des ajouts voulus. `downloads.liked` porte ce choix jusqu'au
# morceau ; NULL (une ligne créée avant la colonne) retombe sur la source.
LIKED_BY_DEFAULT = {"search": 0, "radar": 0}


def default_liked(source: str | None) -> int:
    return LIKED_BY_DEFAULT.get(str(source or ""), 1)


def job_liked(job: dict) -> bool:
    """Le like voulu par ce job, y compris pour une ligne d'avant la colonne `liked`."""
    value = job.get("liked")
    return bool(default_liked(job.get("source"))) if value is None else bool(value)


def apply_liked(conn: sqlite3.Connection, track_id: int, liked: bool | int | None) -> None:
    """Le like d'un job ne retire jamais un like : il ne fait que passer liked de 0 à 1."""
    if not liked:
        return
    row = conn.execute("SELECT liked FROM tracks WHERE id = ?", (int(track_id),)).fetchone()
    if row is None or row["liked"]:
        return
    conn.execute("UPDATE tracks SET liked = 1, liked_at = ? WHERE id = ?", (now_iso(), int(track_id)))


def like_album(conn: sqlite3.Connection, album_id: int | None) -> None:
    """Télécharger un album entier, c'est le garder : sa fiche entre dans la bibliothèque.

    Comme `apply_liked`, ne fait que monter : un album déjà aimé garde sa date, un album qui entre
    prend celle d'aujourd'hui."""
    if not album_id:
        return
    conn.execute("UPDATE albums SET liked = 1, liked_at = ? WHERE id = ? AND liked = 0",
                 (now_iso(), int(album_id)))


def find_existing_track(conn: sqlite3.Connection, *, video_id: str | None = None, isrc: str | None = None,
                        title: str | None = None, artist: str | None = None) -> int | None:
    """A track already in the library for this video, ISRC, or (artist, title) pair."""
    if video_id:
        r = conn.execute("SELECT id FROM tracks WHERE yt_id = ? LIMIT 1", (video_id,)).fetchone()
        if r:
            return int(r[0])
    if isrc:
        r = conn.execute("SELECT id FROM tracks WHERE isrc = ? LIMIT 1", (isrc.strip().upper(),)).fetchone()
        if r:
            return int(r[0])
    if title and artist:
        tkey, akey = name_key(title), name_key(artist)
        if tkey and akey:
            for r in conn.execute(
                "SELECT t.id, t.title FROM tracks t JOIN artists ar ON ar.id = t.artist_id WHERE ar.name_key = ?",
                (akey,),
            ).fetchall():
                if name_key(r["title"]) == tkey:
                    return int(r["id"])
    return None


def active_download_for_video(conn: sqlite3.Connection, video_id: str) -> dict | None:
    r = conn.execute(
        f"SELECT * FROM downloads WHERE video_id = ? AND status IN ({', '.join('?' for _ in ACTIVE)}) "
        "ORDER BY id DESC LIMIT 1", (video_id, *ACTIVE)).fetchone()
    return dict(r) if r else None


def create_download(conn: sqlite3.Connection, *, source: str, title: str | None = None, artist: str | None = None,
                    album: str | None = None, duration: float | None = None, ref_duration: float | None = None,
                    isrc: str | None = None, video_id: str | None = None, thumbnail: str | None = None,
                    query: str | None = None, playlist_id: int | None = None,
                    status: str = "queued", track_id: int | None = None,
                    track_no: int | None = None, disc_no: int | None = None, year: int | None = None,
                    liked: bool | None = None) -> int:
    if source not in SOURCES:
        raise ValueError(f"unknown download source: {source}")
    ts = now_iso()
    cur = conn.execute(
        """INSERT INTO downloads (status, source, query, video_id, title, artist, album, duration, ref_duration,
               isrc, track_no, disc_no, year, thumbnail, playlist_id, progress, track_id, liked,
               created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (status, source, query, video_id, title, artist, album, duration, ref_duration,
         (isrc or None) and isrc.strip().upper(), _int_or_none(track_no), _int_or_none(disc_no), _int_or_none(year),
         thumbnail, playlist_id, 1.0 if status == "done" else 0.0, track_id,
         int(bool(liked)) if liked is not None else default_liked(source), ts, ts),
    )
    return int(cur.lastrowid)


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def update_download(conn: sqlite3.Connection, download_id: int, **fields: Any) -> None:
    if not fields:
        return
    if "candidates" in fields and not isinstance(fields["candidates"], (str, type(None))):
        fields["candidates"] = json.dumps(fields["candidates"], ensure_ascii=False)
    fields["updated_at"] = now_iso()
    cols = list(fields)
    conn.execute(f"UPDATE downloads SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?",
                 [fields[c] for c in cols] + [download_id])


def download_json(conn: sqlite3.Connection, r: sqlite3.Row | dict, music_dir=None) -> dict[str, Any]:
    d = dict(r)
    candidates = None
    if d.get("candidates"):
        try:
            candidates = json.loads(d["candidates"])
        except ValueError:
            candidates = None
    track = get_track(conn, d["track_id"], music_dir) if d.get("track_id") else None
    return {
        "id": d["id"],
        "status": d["status"],
        "source": d["source"],
        "title": d.get("title"),
        "artist": d.get("artist"),
        "album": d.get("album"),
        "video_id": d.get("video_id"),
        "thumbnail": d.get("thumbnail"),
        "progress": d.get("progress") or 0,
        "error": d.get("error"),
        "ref_duration": d.get("ref_duration"),
        "track_id": d.get("track_id"),
        "track": track,
        "playlist_id": d.get("playlist_id"),
        "candidates": candidates if d["status"] == "choice" else None,
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
    }


def get_download(conn: sqlite3.Connection, download_id: int, music_dir=None) -> dict | None:
    r = conn.execute("SELECT * FROM downloads WHERE id = ?", (download_id,)).fetchone()
    return download_json(conn, r, music_dir) if r else None
