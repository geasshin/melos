"""SQLite: one file, WAL, one short connection per operation.

Never hold a connection across a network call: open, read or write, close.
`with app.db() as conn:` commits on success and rolls back on error.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS artists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    name_key    TEXT NOT NULL UNIQUE,
    deezer_id   INTEGER,
    image_url   TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS albums (
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL,
    title_key   TEXT NOT NULL,
    artist_id   INTEGER NOT NULL REFERENCES artists(id) ON DELETE CASCADE,
    year        INTEGER,
    cover       TEXT,
    deezer_id   INTEGER,
    created_at  TEXT NOT NULL,
    UNIQUE (artist_id, title_key)
);

CREATE TABLE IF NOT EXISTS tracks (
    id              INTEGER PRIMARY KEY,
    title           TEXT NOT NULL,
    artist_id       INTEGER NOT NULL REFERENCES artists(id),
    artist_credit   TEXT,
    album_id        INTEGER REFERENCES albums(id) ON DELETE SET NULL,
    track_no        INTEGER,
    disc_no         INTEGER,
    year            INTEGER,
    duration        REAL,
    path            TEXT NOT NULL UNIQUE,
    size            INTEGER,
    mime            TEXT,
    cover           TEXT,
    source          TEXT NOT NULL,
    managed         INTEGER NOT NULL DEFAULT 0,
    yt_id           TEXT,
    isrc            TEXT,
    deezer_id       INTEGER,
    liked           INTEGER NOT NULL DEFAULT 0,
    liked_at        TEXT,
    play_count      INTEGER NOT NULL DEFAULT 0,
    last_played_at  TEXT,
    added_at        TEXT NOT NULL,
    mtime           REAL
);
CREATE INDEX IF NOT EXISTS tracks_artist ON tracks(artist_id);
CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album_id);
CREATE INDEX IF NOT EXISTS tracks_yt ON tracks(yt_id);
CREATE INDEX IF NOT EXISTS tracks_isrc ON tracks(isrc);
CREATE INDEX IF NOT EXISTS tracks_liked ON tracks(liked, liked_at);
CREATE INDEX IF NOT EXISTS tracks_added ON tracks(added_at);

CREATE TABLE IF NOT EXISTS plays (
    id          INTEGER PRIMARY KEY,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    played_at   TEXT NOT NULL,
    seconds     REAL,
    completed   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS plays_track ON plays(track_id);
CREATE INDEX IF NOT EXISTS plays_at ON plays(played_at);

CREATE TABLE IF NOT EXISTS playlists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'user',
    description TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS playlist_tracks (
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    added_at    TEXT NOT NULL,
    PRIMARY KEY (playlist_id, track_id)
);
CREATE INDEX IF NOT EXISTS playlist_tracks_order ON playlist_tracks(playlist_id, position);

CREATE TABLE IF NOT EXISTS smart_playlists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    rules       TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS downloads (
    id            INTEGER PRIMARY KEY,
    status        TEXT NOT NULL,
    source        TEXT NOT NULL,
    query         TEXT,
    video_id      TEXT,
    title         TEXT,
    artist        TEXT,
    album         TEXT,
    duration      REAL,
    ref_duration  REAL,
    isrc          TEXT,
    track_no      INTEGER,
    disc_no       INTEGER,
    year          INTEGER,
    thumbnail     TEXT,
    playlist_id   INTEGER REFERENCES playlists(id) ON DELETE SET NULL,
    candidates    TEXT,
    progress      REAL NOT NULL DEFAULT 0,
    error         TEXT,
    track_id      INTEGER REFERENCES tracks(id) ON DELETE SET NULL,
    attempts      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS downloads_status ON downloads(status);

CREATE TABLE IF NOT EXISTS follows (
    id                 INTEGER PRIMARY KEY,
    artist_id          INTEGER REFERENCES artists(id) ON DELETE SET NULL,
    name               TEXT NOT NULL,
    deezer_id          INTEGER NOT NULL UNIQUE,
    picture            TEXT,
    last_release_date  TEXT,
    last_checked_at    TEXT,
    created_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS radar_releases (
    deezer_album_id  INTEGER PRIMARY KEY,
    follow_id        INTEGER REFERENCES follows(id) ON DELETE CASCADE,
    artist           TEXT,
    title            TEXT,
    release_date     TEXT,
    record_type      TEXT,
    cover_url        TEXT,
    track_count      INTEGER,
    queued_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mixes (
    id          INTEGER PRIMARY KEY,
    day         TEXT NOT NULL,
    slot        INTEGER NOT NULL,
    kind        TEXT NOT NULL,
    name        TEXT NOT NULL,
    subtitle    TEXT,
    seed_artist_id INTEGER,
    track_ids   TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    UNIQUE (day, slot)
);

CREATE TABLE IF NOT EXISTS custom_mixes (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS custom_mix_artists (
    mix_id      INTEGER NOT NULL REFERENCES custom_mixes(id) ON DELETE CASCADE,
    artist_id   INTEGER NOT NULL REFERENCES artists(id) ON DELETE CASCADE,
    PRIMARY KEY (mix_id, artist_id)
);

CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT
);

CREATE TABLE IF NOT EXISTS player_state (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    state       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
"""


def now_iso() -> str:
    """UTC timestamp, second precision, ISO 8601 with Z. Sorts lexicographically."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _open(path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def connect(path: Path | str) -> Iterator[sqlite3.Connection]:
    conn = _open(path)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def init(path: Path | str) -> None:
    conn = _open(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        _migrate(conn, version)
        if version < SCHEMA_VERSION:
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        _ensure_radar_playlist(conn)
        conn.commit()
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection, version: int) -> None:
    """Additive migrations for databases created by an earlier schema."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(downloads)").fetchall()}
    for col in ("track_no", "disc_no", "year"):
        if col not in cols:
            conn.execute(f"ALTER TABLE downloads ADD COLUMN {col} INTEGER")


def _ensure_radar_playlist(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT id FROM playlists WHERE kind = 'radar'").fetchone()
    if row is None:
        ts = now_iso()
        conn.execute(
            "INSERT INTO playlists (name, kind, description, created_at, updated_at) VALUES (?, 'radar', ?, ?, ?)",
            ("Radar", "Nouveautés des artistes suivis, gardées trente jours sans like.", ts, ts),
        )


def rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [dict(r) for r in cursor.fetchall()]


def row(cursor: sqlite3.Cursor) -> dict[str, Any] | None:
    r = cursor.fetchone()
    return dict(r) if r is not None else None


def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    r = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if r is None or r[0] is None:
        return default
    try:
        return json.loads(r[0])
    except (TypeError, ValueError):
        return r[0]


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def radar_playlist_id(conn: sqlite3.Connection) -> int:
    r = conn.execute("SELECT id FROM playlists WHERE kind = 'radar'").fetchone()
    if r is None:
        _ensure_radar_playlist(conn)
        r = conn.execute("SELECT id FROM playlists WHERE kind = 'radar'").fetchone()
    return int(r[0])
