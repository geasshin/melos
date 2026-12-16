-- Melos schema 20 : DDL d’une base neuve, tel que melos.db.init la crée quand SCHEMA_VERSION vaut 20.
-- Source : sqlite_master d’une base fabriquée par db.init (aucune recopie à la main) ; les tables
-- d’ombre des index plein texte (tracks_fts_*, lyrics_fts_*) ne sont pas écrites, SQLite les recrée
-- avec leur table virtuelle. Rejoué par tests/test_migrations.py, qui y pose le jeu de lignes.
-- `plays` porte le texte laissé par la migration du schéma 5 : db.init rejoue les migrations depuis
-- la version 0, même sur une base neuve, et c’est cet état-là qu’une version publiée laisse.
-- Schéma 20 : `album_credits` et `albums.credits_checked_at` (C-49, 16 décembre 2026). Les artistes
-- principaux d’un album selon le catalogue ; la vue `track_artists` en tire les titres de chaque artiste,
-- et les déclencheurs de l’index plein texte écrivent ces noms dans la colonne `artist`.

-- Tables
CREATE TABLE album_credits (
    album_id    INTEGER NOT NULL REFERENCES albums(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    name_key    TEXT NOT NULL,
    deezer_id   INTEGER,
    position    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (album_id, name_key)
);

CREATE TABLE albums (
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
    -- 1 quand une pochette a été choisie à la main : la réparation automatique ne la remplace plus.
    cover_locked INTEGER NOT NULL DEFAULT 0,
    -- Dernière lecture des artistes principaux de l’album au catalogue (schéma 20). NULL tant que
    -- la tâche de fond ne l’a pas lu : elle passe alors le prendre.
    credits_checked_at TEXT,
    UNIQUE (artist_id, title_key)
);

CREATE TABLE artists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    name_key    TEXT NOT NULL UNIQUE,
    deezer_id   INTEGER,
    image_url   TEXT,
    created_at  TEXT NOT NULL,
    -- Un artiste aimé est dans la bibliothèque même sans titre, et le Radar surveille ses sorties
    -- (schéma 16, décision du 9 décembre 2026) : c’est le seul état de suivi, le Radar le lit.
    liked       INTEGER NOT NULL DEFAULT 0,
    liked_at    TEXT,
    -- Ce que le Radar a vu de lui : la sortie la plus récente déjà connue, et son dernier passage.
    -- NULL tant que le Radar n’a pas posé de repère : il le pose sans rien mettre en file.
    radar_release_date  TEXT,
    radar_checked_at    TEXT
);

CREATE TABLE custom_mix_artists (
    mix_id      INTEGER NOT NULL REFERENCES custom_mixes(id) ON DELETE CASCADE,
    artist_id   INTEGER NOT NULL REFERENCES artists(id) ON DELETE CASCADE,
    PRIMARY KEY (mix_id, artist_id)
);

CREATE TABLE custom_mixes (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    image       TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE downloads (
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

CREATE TABLE jobs (
    name        TEXT PRIMARY KEY,
    status      TEXT NOT NULL,
    state       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE mixes (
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

CREATE TABLE player_state (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    state       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE playlist_tracks (
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    added_at    TEXT NOT NULL,
    PRIMARY KEY (playlist_id, track_id)
);

CREATE TABLE playlists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'user',
    description TEXT,
    image       TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE "plays" (
                id          INTEGER PRIMARY KEY,
                track_id    INTEGER REFERENCES tracks(id) ON DELETE SET NULL,
                played_at   TEXT NOT NULL,
                seconds     REAL,
                completed   INTEGER NOT NULL DEFAULT 0,
                title       TEXT,
                artist      TEXT,
                duration    REAL
            , client_id TEXT, context_kind TEXT, context_id INTEGER);

CREATE TABLE radar_releases (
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

CREATE TABLE settings (
    key    TEXT PRIMARY KEY,
    value  TEXT
);

CREATE TABLE tracks (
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
    mtime           REAL,
    -- Niveau sonore mesuré (LUFS, décision A10) et date de la mesure. `loudness_at` posé avec
    -- un niveau NULL dit « mesuré, sans résultat » : ce titre ne repasse pas à chaque réveil.
    loudness        REAL,
    loudness_at     TEXT,
    -- Champs corrigés à la main (JSON : title, artist, album, year, track_no, disc_no). Un réimport
    -- ne les remplace plus : les tags du fichier ne remplissent que le vide (décision V7).
    edited          TEXT,
    -- Masqué depuis son album (décision du 9 décembre 2026) : le titre reste dans la bibliothèque,
    -- sur le disque, et se joue si on clique sa ligne ; il n’est simplement plus proposé.
    muted           INTEGER NOT NULL DEFAULT 0,
    -- Retiré de la bibliothèque (décision du 10 décembre 2026) : la ligne et le fichier restent
    -- trente jours, le temps que la Corbeille puisse le rendre. Nul tant que le titre y est.
    removed_at      TEXT
);

CREATE TABLE unavailable_tracks (
  title_key TEXT NOT NULL,
  artist_key TEXT NOT NULL,
  reference_duration REAL,
  checked_at TEXT NOT NULL,
  PRIMARY KEY (title_key, artist_key)
);

-- Index plein texte (tables virtuelles FTS5)
CREATE VIRTUAL TABLE lyrics_fts USING fts5(track_id UNINDEXED, text, tokenize = 'unicode61 remove_diacritics 2');

CREATE VIRTUAL TABLE tracks_fts USING fts5(
    title,
    artist,
    album,
    tokenize = 'unicode61 remove_diacritics 2'
);

-- Vues
CREATE VIEW track_artists AS
SELECT t.id AS track_id, t.artist_id AS artist_id FROM tracks t
UNION
SELECT t.id, ar.id FROM album_credits c
JOIN artists ar ON ar.name_key = c.name_key OR (c.deezer_id IS NOT NULL AND ar.deezer_id = c.deezer_id)
JOIN tracks t ON t.album_id = c.album_id;

-- Index et déclencheurs
CREATE INDEX album_credits_deezer_id ON album_credits(deezer_id);

CREATE INDEX album_credits_name_key ON album_credits(name_key);

CREATE INDEX downloads_status ON downloads(status);

CREATE TRIGGER lyrics_fts_delete AFTER DELETE ON tracks BEGIN DELETE FROM lyrics_fts WHERE track_id = old.id; END;

CREATE INDEX playlist_tracks_order ON playlist_tracks(playlist_id, position);

CREATE INDEX plays_at ON plays(played_at);

CREATE UNIQUE INDEX plays_client ON plays(client_id) WHERE client_id IS NOT NULL;

CREATE INDEX plays_context ON plays(context_kind, context_id);

CREATE TRIGGER plays_context_albums AFTER DELETE ON albums BEGIN UPDATE plays SET context_kind = NULL, context_id = NULL WHERE context_kind = 'album' AND context_id = old.id; END;

CREATE TRIGGER plays_context_custom_mixes AFTER DELETE ON custom_mixes BEGIN UPDATE plays SET context_kind = NULL, context_id = NULL WHERE context_kind = 'custom-mix' AND context_id = old.id; END;

CREATE TRIGGER plays_context_playlists AFTER DELETE ON playlists BEGIN UPDATE plays SET context_kind = NULL, context_id = NULL WHERE context_kind = 'playlist' AND context_id = old.id; END;

CREATE INDEX plays_track ON plays(track_id);

CREATE INDEX tracks_added ON tracks(added_at);

CREATE INDEX tracks_album ON tracks(album_id);

CREATE INDEX tracks_artist ON tracks(artist_id);

CREATE TRIGGER tracks_fts_album AFTER UPDATE OF title ON albums BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE album_id = new.id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title, COALESCE((SELECT name FROM artists WHERE id = t.artist_id), '') || COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c WHERE c.album_id = t.album_id AND c.name_key <> COALESCE((SELECT name_key FROM artists WHERE id = t.artist_id), '')), ''), COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.album_id = new.id;
END;

CREATE TRIGGER tracks_fts_artist AFTER UPDATE OF name ON artists BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE artist_id = new.id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title, COALESCE((SELECT name FROM artists WHERE id = t.artist_id), '') || COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c WHERE c.album_id = t.album_id AND c.name_key <> COALESCE((SELECT name_key FROM artists WHERE id = t.artist_id), '')), ''), COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.artist_id = new.id;
END;

CREATE TRIGGER tracks_fts_credit_delete AFTER DELETE ON album_credits BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE album_id = old.album_id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title, COALESCE((SELECT name FROM artists WHERE id = t.artist_id), '') || COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c WHERE c.album_id = t.album_id AND c.name_key <> COALESCE((SELECT name_key FROM artists WHERE id = t.artist_id), '')), ''), COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.album_id = old.album_id;
END;

CREATE TRIGGER tracks_fts_credit_insert AFTER INSERT ON album_credits BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE album_id = new.album_id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title, COALESCE((SELECT name FROM artists WHERE id = t.artist_id), '') || COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c WHERE c.album_id = t.album_id AND c.name_key <> COALESCE((SELECT name_key FROM artists WHERE id = t.artist_id), '')), ''), COALESCE((SELECT title FROM albums WHERE id = t.album_id), '')
    FROM tracks t WHERE t.album_id = new.album_id;
END;

CREATE TRIGGER tracks_fts_delete AFTER DELETE ON tracks BEGIN
    DELETE FROM tracks_fts WHERE rowid = old.id;
END;

CREATE TRIGGER tracks_fts_insert AFTER INSERT ON tracks BEGIN
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT new.id, new.title, COALESCE((SELECT name FROM artists WHERE id = new.artist_id), '') || COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c WHERE c.album_id = new.album_id AND c.name_key <> COALESCE((SELECT name_key FROM artists WHERE id = new.artist_id), '')), ''), COALESCE((SELECT title FROM albums WHERE id = new.album_id), '');
END;

CREATE TRIGGER tracks_fts_update AFTER UPDATE OF title, artist_id, album_id ON tracks BEGIN
    DELETE FROM tracks_fts WHERE rowid = old.id;
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT new.id, new.title, COALESCE((SELECT name FROM artists WHERE id = new.artist_id), '') || COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c WHERE c.album_id = new.album_id AND c.name_key <> COALESCE((SELECT name_key FROM artists WHERE id = new.artist_id), '')), ''), COALESCE((SELECT title FROM albums WHERE id = new.album_id), '');
END;

CREATE INDEX tracks_isrc ON tracks(isrc);

CREATE INDEX tracks_liked ON tracks(liked, liked_at);

CREATE INDEX tracks_yt ON tracks(yt_id);
