-- Melos Cloud D1 schema (ported from melos/db.py schema v20).
-- Note: D1 manages journaling itself; never run PRAGMA journal_mode or wal_autocheckpoint.
-- All FTS5 declarations use lowercase `fts5` as required by Cloudflare D1.

CREATE TABLE IF NOT EXISTS artists (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    name_key            TEXT NOT NULL UNIQUE,
    deezer_id           INTEGER,
    image_url           TEXT,
    created_at          TEXT NOT NULL,
    liked               INTEGER NOT NULL DEFAULT 0,
    liked_at            TEXT,
    radar_release_date  TEXT,
    radar_checked_at    TEXT
);

CREATE TABLE IF NOT EXISTS albums (
    id                  INTEGER PRIMARY KEY,
    title               TEXT NOT NULL,
    title_key           TEXT NOT NULL,
    artist_id           INTEGER NOT NULL REFERENCES artists(id) ON DELETE CASCADE,
    year                INTEGER,
    cover               TEXT,
    deezer_id           INTEGER,
    created_at          TEXT NOT NULL,
    liked               INTEGER NOT NULL DEFAULT 0,
    liked_at            TEXT,
    cover_locked        INTEGER NOT NULL DEFAULT 0,
    credits_checked_at  TEXT,
    UNIQUE (artist_id, title_key)
);

CREATE TABLE IF NOT EXISTS album_credits (
    album_id    INTEGER NOT NULL REFERENCES albums(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    name_key    TEXT NOT NULL,
    deezer_id   INTEGER,
    position    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (album_id, name_key)
);
CREATE INDEX IF NOT EXISTS album_credits_name_key ON album_credits(name_key);
CREATE INDEX IF NOT EXISTS album_credits_deezer_id ON album_credits(deezer_id);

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
    r2_key          TEXT NOT NULL UNIQUE,
    sha256          TEXT,
    size            INTEGER,
    mime            TEXT,
    cover           TEXT,
    source          TEXT NOT NULL,
    managed         INTEGER NOT NULL DEFAULT 1,
    yt_id           TEXT,
    isrc            TEXT,
    deezer_id       INTEGER,
    liked           INTEGER NOT NULL DEFAULT 0,
    liked_at        TEXT,
    play_count      INTEGER NOT NULL DEFAULT 0,
    last_played_at  TEXT,
    added_at        TEXT NOT NULL,
    mtime           REAL,
    loudness        REAL,
    loudness_at     TEXT,
    edited          TEXT,
    muted           INTEGER NOT NULL DEFAULT 0,
    removed_at      TEXT
);
CREATE INDEX IF NOT EXISTS tracks_artist ON tracks(artist_id);
CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album_id);
CREATE INDEX IF NOT EXISTS tracks_yt ON tracks(yt_id);
CREATE INDEX IF NOT EXISTS tracks_isrc ON tracks(isrc);
CREATE INDEX IF NOT EXISTS tracks_liked ON tracks(liked, liked_at);
CREATE INDEX IF NOT EXISTS tracks_added ON tracks(added_at);
CREATE INDEX IF NOT EXISTS tracks_removed ON tracks(removed_at);

CREATE TABLE IF NOT EXISTS plays (
    id              INTEGER PRIMARY KEY,
    track_id        INTEGER REFERENCES tracks(id) ON DELETE SET NULL,
    played_at       TEXT NOT NULL,
    seconds         REAL,
    completed       INTEGER NOT NULL DEFAULT 0,
    title           TEXT,
    artist          TEXT,
    duration        REAL,
    client_id       TEXT,
    context_kind    TEXT,
    context_id      INTEGER
);
CREATE INDEX IF NOT EXISTS plays_track ON plays(track_id);
CREATE INDEX IF NOT EXISTS plays_at ON plays(played_at);
CREATE UNIQUE INDEX IF NOT EXISTS plays_client ON plays(client_id) WHERE client_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS plays_context ON plays(context_kind, context_id);

CREATE TABLE IF NOT EXISTS jobs (
    name        TEXT PRIMARY KEY,
    status      TEXT NOT NULL,
    state       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS playlists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'user',
    description TEXT,
    image       TEXT,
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
    liked         INTEGER,
    attempts      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS downloads_status ON downloads(status);

CREATE TABLE IF NOT EXISTS unavailable_tracks (
    title_key           TEXT NOT NULL,
    artist_key          TEXT NOT NULL,
    reference_duration  REAL,
    checked_at          TEXT NOT NULL,
    PRIMARY KEY (title_key, artist_key)
);

CREATE TABLE IF NOT EXISTS radar_releases (
    deezer_album_id  INTEGER PRIMARY KEY,
    artist_id        INTEGER REFERENCES artists(id) ON DELETE CASCADE,
    artist           TEXT,
    title            TEXT,
    release_date     TEXT,
    record_type      TEXT,
    cover_url        TEXT,
    track_count      INTEGER,
    queued_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mixes (
    id              INTEGER PRIMARY KEY,
    day             TEXT NOT NULL,
    slot            INTEGER NOT NULL,
    kind            TEXT NOT NULL,
    name            TEXT NOT NULL,
    subtitle        TEXT,
    seed_artist_id  INTEGER,
    track_ids       TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    UNIQUE (day, slot)
);

CREATE TABLE IF NOT EXISTS custom_mixes (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    image       TEXT,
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

-- Cloud-specific tables
CREATE TABLE IF NOT EXISTS lyrics_cache (
    track_id    INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    status      TEXT NOT NULL,
    payload     TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    expires_at  REAL
);

CREATE TABLE IF NOT EXISTS offline_devices (
    name        TEXT PRIMARY KEY,
    payload     TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_passkeys (
    id            TEXT PRIMARY KEY,
    public_key    TEXT NOT NULL,
    counter       INTEGER NOT NULL DEFAULT 0,
    transports    TEXT,
    device_name   TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    last_used_at  TEXT
);

CREATE TABLE IF NOT EXISTS auth_challenges (
    challenge   TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    expires_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_attempts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ip            TEXT NOT NULL,
    attempted_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_attempts_ip_time ON auth_attempts(ip, attempted_at);

-- Context cleanup triggers (same as schema v19)
CREATE TRIGGER IF NOT EXISTS plays_context_albums AFTER DELETE ON albums BEGIN
    UPDATE plays SET context_kind = NULL, context_id = NULL
    WHERE context_kind = 'album' AND context_id = old.id;
END;

CREATE TRIGGER IF NOT EXISTS plays_context_playlists AFTER DELETE ON playlists BEGIN
    UPDATE plays SET context_kind = NULL, context_id = NULL
    WHERE context_kind = 'playlist' AND context_id = old.id;
END;

CREATE TRIGGER IF NOT EXISTS plays_context_custom_mixes AFTER DELETE ON custom_mixes BEGIN
    UPDATE plays SET context_kind = NULL, context_id = NULL
    WHERE context_kind = 'custom-mix' AND context_id = old.id;
END;

-- View linking tracks to all main artists (same as schema v20)
CREATE VIEW IF NOT EXISTS track_artists AS
SELECT t.id AS track_id, t.artist_id AS artist_id FROM tracks t
UNION
SELECT t.id, ar.id FROM album_credits c
JOIN artists ar ON ar.name_key = c.name_key OR (c.deezer_id IS NOT NULL AND ar.deezer_id = c.deezer_id)
JOIN tracks t ON t.album_id = c.album_id;

-- Full-text search tables (lowercase fts5 for D1 compatibility)
CREATE VIRTUAL TABLE IF NOT EXISTS tracks_fts USING fts5(
    title,
    artist,
    album,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE IF NOT EXISTS lyrics_fts USING fts5(
    track_id UNINDEXED,
    text,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS lyrics_fts_delete AFTER DELETE ON tracks BEGIN
    DELETE FROM lyrics_fts WHERE track_id = old.id;
END;

-- FTS5 maintenance triggers for tracks_fts (same semantics as melos/db.py schema v20)
CREATE TRIGGER IF NOT EXISTS tracks_fts_insert AFTER INSERT ON tracks BEGIN
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT new.id, new.title,
        COALESCE((SELECT name FROM artists WHERE id = new.artist_id), '') ||
        COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c
                  WHERE c.album_id = new.album_id AND c.name_key <>
                  COALESCE((SELECT name_key FROM artists WHERE id = new.artist_id), '')), ''),
        COALESCE((SELECT title FROM albums WHERE id = new.album_id), '');
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_update AFTER UPDATE OF title, artist_id, album_id ON tracks BEGIN
    DELETE FROM tracks_fts WHERE rowid = old.id;
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT new.id, new.title,
        COALESCE((SELECT name FROM artists WHERE id = new.artist_id), '') ||
        COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c
                  WHERE c.album_id = new.album_id AND c.name_key <>
                  COALESCE((SELECT name_key FROM artists WHERE id = new.artist_id), '')), ''),
        COALESCE((SELECT title FROM albums WHERE id = new.album_id), '');
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_delete AFTER DELETE ON tracks BEGIN
    DELETE FROM tracks_fts WHERE rowid = old.id;
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_artist AFTER UPDATE OF name ON artists BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE artist_id = new.id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title,
        COALESCE((SELECT name FROM artists WHERE id = t.artist_id), '') ||
        COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c
                  WHERE c.album_id = t.album_id AND c.name_key <>
                  COALESCE((SELECT name_key FROM artists WHERE id = t.artist_id), '')), ''),
        COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.artist_id = new.id;
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_album AFTER UPDATE OF title ON albums BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE album_id = new.id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title,
        COALESCE((SELECT name FROM artists WHERE id = t.artist_id), '') ||
        COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c
                  WHERE c.album_id = t.album_id AND c.name_key <>
                  COALESCE((SELECT name_key FROM artists WHERE id = t.artist_id), '')), ''),
        COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.album_id = new.id;
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_credit_insert AFTER INSERT ON album_credits BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE album_id = new.album_id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title,
        COALESCE((SELECT name FROM artists WHERE id = t.artist_id), '') ||
        COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c
                  WHERE c.album_id = t.album_id AND c.name_key <>
                  COALESCE((SELECT name_key FROM artists WHERE id = t.artist_id), '')), ''),
        COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.album_id = new.album_id;
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_credit_delete AFTER DELETE ON album_credits BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE album_id = old.album_id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title,
        COALESCE((SELECT name FROM artists WHERE id = t.artist_id), '') ||
        COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c
                  WHERE c.album_id = t.album_id AND c.name_key <>
                  COALESCE((SELECT name_key FROM artists WHERE id = t.artist_id), '')), ''),
        COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.album_id = old.album_id;
END;

-- Seed system playlists
INSERT OR IGNORE INTO playlists (name, kind, description, created_at, updated_at)
VALUES ('Radar', 'radar', 'Nouveautés des artistes suivis, gardées trente jours sans like.', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');

INSERT OR IGNORE INTO playlists (name, kind, description, created_at, updated_at)
VALUES ('Importés', 'imports', NULL, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');
