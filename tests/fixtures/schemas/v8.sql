-- Melos schema 8 : DDL de melos/db.py quand SCHEMA_VERSION valait 8.
-- Source : git show 61d83a2:melos/db.py (2026-12-07), bloc SCHEMA.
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
    liked       INTEGER NOT NULL DEFAULT 0,
    liked_at    TEXT,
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

-- Table des écoutes telle qu’une base de cette version la porte réellement : la migration 5
-- la reconstruit à la création (ON DELETE SET NULL), le bloc SCHEMA ne le dit pas.
CREATE TABLE IF NOT EXISTS plays (
                id          INTEGER PRIMARY KEY,
                track_id    INTEGER REFERENCES tracks(id) ON DELETE SET NULL,
                played_at   TEXT NOT NULL,
                seconds     REAL,
                completed   INTEGER NOT NULL DEFAULT 0,
                title       TEXT,
                artist      TEXT,
                duration    REAL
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
    liked         INTEGER,
    attempts      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS downloads_status ON downloads(status);

-- Les morceaux dont on sait qu'aucune version vérifiable n'existe sur la route de téléchargement.
CREATE TABLE IF NOT EXISTS unavailable_tracks (
  title_key TEXT NOT NULL,
  artist_key TEXT NOT NULL,
  reference_duration REAL,
  checked_at TEXT NOT NULL,
  PRIMARY KEY (title_key, artist_key)
);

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

-- Full-text search over the library. One row per track, keyed by tracks.id.
-- remove_diacritics 2 is what makes "angele" find "Angèle": both the indexed text
-- and the query are reduced to their unaccented letters.
CREATE VIRTUAL TABLE IF NOT EXISTS tracks_fts USING fts5(
    title,
    artist,
    album,
    tokenize = 'unicode61 remove_diacritics 2'
);

-- Triggers keep the index in step with the three tables that feed it. They are
-- IF NOT EXISTS so init() can replay this script on every start.
CREATE TRIGGER IF NOT EXISTS tracks_fts_insert AFTER INSERT ON tracks BEGIN
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT new.id, new.title,
           COALESCE((SELECT name FROM artists WHERE id = new.artist_id), ''),
           COALESCE((SELECT title FROM albums WHERE id = new.album_id), '');
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_update AFTER UPDATE OF title, artist_id, album_id ON tracks BEGIN
    DELETE FROM tracks_fts WHERE rowid = old.id;
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT new.id, new.title,
           COALESCE((SELECT name FROM artists WHERE id = new.artist_id), ''),
           COALESCE((SELECT title FROM albums WHERE id = new.album_id), '');
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_delete AFTER DELETE ON tracks BEGIN
    DELETE FROM tracks_fts WHERE rowid = old.id;
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_artist AFTER UPDATE OF name ON artists BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE artist_id = new.id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title, new.name,
           COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.artist_id = new.id;
END;

CREATE TRIGGER IF NOT EXISTS tracks_fts_album AFTER UPDATE OF title ON albums BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE album_id = new.id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title,
           COALESCE((SELECT name FROM artists WHERE id = t.artist_id), ''),
           new.title
    FROM tracks t WHERE t.album_id = new.id;
END;
