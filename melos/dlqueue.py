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
                    track_no: int | None = None, disc_no: int | None = None, year: int | None = None) -> int:
    if source not in SOURCES:
        raise ValueError(f"unknown download source: {source}")
    ts = now_iso()
    cur = conn.execute(
        """INSERT INTO downloads (status, source, query, video_id, title, artist, album, duration, ref_duration,
               isrc, track_no, disc_no, year, thumbnail, playlist_id, progress, track_id, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (status, source, query, video_id, title, artist, album, duration, ref_duration,
         (isrc or None) and isrc.strip().upper(), _int_or_none(track_no), _int_or_none(disc_no), _int_or_none(year),
         thumbnail, playlist_id, 1.0 if status == "done" else 0.0, track_id, ts, ts),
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
