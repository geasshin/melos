-- Melos schema 2 : DDL de melos/db.py quand SCHEMA_VERSION valait 2.
-- Source : git show 0d66ad1:melos/db.py (2026-12-06), bloc SCHEMA.
-- Rejoué par tests/test_migrations.py avant melos.db.init().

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
