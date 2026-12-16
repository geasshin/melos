"""SQLite: one file, WAL, one short connection per operation.

Never hold a connection across a network call: open, read or write, close.
`with app.db() as conn:` commits on success and rolls back on error.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 20

# A permanent server must not let its WAL grow without bound. 512 pages is about 2 MB
# with the default page size: a checkpoint runs often enough to keep the file small.
WAL_AUTOCHECKPOINT = 512
# After a checkpoint resets the WAL, keep at most 16 MB on disk for the next writers.
JOURNAL_SIZE_LIMIT = 16 * 1024 * 1024

log = logging.getLogger("melos.db")
_checked_paths: set[str] = set()
_checked_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS artists (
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
    -- 1 quand une pochette a été choisie à la main : la réparation automatique ne la remplace plus.
    cover_locked INTEGER NOT NULL DEFAULT 0,
    -- Dernière lecture des artistes principaux de l’album au catalogue (schéma 20). NULL tant que
    -- la tâche de fond ne l’a pas lu : elle passe alors le prendre.
    credits_checked_at TEXT,
    UNIQUE (artist_id, title_key)
);

-- Les artistes principaux d’un album selon le catalogue (schéma 20, C-49). Un album n’a qu’un
-- artiste en base (`albums.artist_id`, celui de ses titres) ; celui-ci garde tous les autres. Ils
-- sont rangés par nom normalisé et identifiant Deezer, jamais par artiste local : un crédit vaut
-- dès qu’un artiste du même nom ou du même identifiant existe, sans créer de fiche vide.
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
CREATE INDEX IF NOT EXISTS tracks_artist ON tracks(artist_id);
CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album_id);
CREATE INDEX IF NOT EXISTS tracks_yt ON tracks(yt_id);
CREATE INDEX IF NOT EXISTS tracks_isrc ON tracks(isrc);
CREATE INDEX IF NOT EXISTS tracks_liked ON tracks(liked, liked_at);
CREATE INDEX IF NOT EXISTS tracks_added ON tracks(added_at);

CREATE TABLE IF NOT EXISTS plays (
    id          INTEGER PRIMARY KEY,
    -- Une écoute survit à la suppression du morceau : c'est la copie du titre qui la raconte,
    -- et les chiffres de l'année ne doivent pas fondre quand on supprime un fichier.
    track_id    INTEGER REFERENCES tracks(id) ON DELETE SET NULL,
    played_at   TEXT NOT NULL,
    seconds     REAL,
    completed   INTEGER NOT NULL DEFAULT 0,
    -- Copie du titre, de l’artiste et de la durée au moment de l’écoute : la suppression d’un
    -- titre ne doit pas effacer son écoute. Une base neuve les déclare ici depuis le schéma 10 ;
    -- avant, seule la migration des bases d’avant le schéma 5 les ajoutait.
    title       TEXT,
    artist      TEXT,
    duration    REAL
    -- client_id TEXT (identifiant posé par l’appareil, unique) : ajouté par la migration 15, qui
    -- tourne aussi sur une base neuve ; l’index unique ne peut vivre qu’après elle.
    -- context_kind TEXT, context_id INTEGER (l’album, la playlist ou le mix personnel dans lequel on
    -- écoutait) : ajoutés par la migration 19, avec les déclencheurs qui les effacent quand l’objet
    -- disparaît.
);
CREATE INDEX IF NOT EXISTS plays_track ON plays(track_id);
CREATE INDEX IF NOT EXISTS plays_at ON plays(played_at);

-- L’état des longs travaux (import de dossier, radar, mises à jour) : un redémarrage le relit
-- au lieu de perdre la progression et d’afficher un travail qui n’existe plus.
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

-- Les morceaux dont on sait qu'aucune version vérifiable n'existe sur la route de téléchargement.
CREATE TABLE IF NOT EXISTS unavailable_tracks (
  title_key TEXT NOT NULL,
  artist_key TEXT NOT NULL,
  reference_duration REAL,
  checked_at TEXT NOT NULL,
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

-- Full-text search over the library. One row per track, keyed by tracks.id.
-- remove_diacritics 2 is what makes "angele" find "Angèle": both the indexed text
-- and the query are reduced to their unaccented letters.
CREATE VIRTUAL TABLE IF NOT EXISTS tracks_fts USING fts5(
    title,
    artist,
    album,
    tokenize = 'unicode61 remove_diacritics 2'
);

-- Les titres d’un artiste : les siens, plus ceux des albums dont il est un artiste principal
-- (schéma 20, C-49). REPLICA 2 est rangé sous son réalisateur, Hologram Lo’, et compte aussi pour
-- Huntrill, crédité avec lui. Le filtre par artiste, la fiche et les compteurs lisent cette vue.
CREATE VIEW IF NOT EXISTS track_artists AS
SELECT t.id AS track_id, t.artist_id AS artist_id FROM tracks t
UNION
SELECT t.id, ar.id FROM album_credits c
JOIN artists ar ON ar.name_key = c.name_key OR (c.deezer_id IS NOT NULL AND ar.deezer_id = c.deezer_id)
JOIN tracks t ON t.album_id = c.album_id;
"""

# Le texte « artiste » d’un titre dans l’index plein texte : son artiste, puis les autres artistes
# principaux de son album (schéma 20). Chercher « Huntrill » trouve ainsi les titres de REPLICA 2.
def _fts_artist(track: str) -> str:
    return (f"COALESCE((SELECT name FROM artists WHERE id = {track}.artist_id), '') || "
            f"COALESCE((SELECT ' ' || group_concat(c.name, ' ') FROM album_credits c "
            f"WHERE c.album_id = {track}.album_id AND c.name_key <> "
            f"COALESCE((SELECT name_key FROM artists WHERE id = {track}.artist_id), '')), '')")


def _fts_album(track: str) -> str:
    return f"COALESCE((SELECT title FROM albums WHERE id = {track}.album_id), '')"


def _fts_refresh_album(album: str) -> str:
    """Réécrit les lignes d’index des titres d’un album (crédits changés)."""
    return (f"DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE album_id = {album});\n"
            f"    INSERT INTO tracks_fts (rowid, title, artist, album)\n"
            f"    SELECT t.id, t.title, {_fts_artist('t')}, {_fts_album('t')}\n"
            f"    FROM tracks t WHERE t.album_id = {album};")


# Triggers keep the index in step with the tables that feed it. They are IF NOT EXISTS so init()
# can replay them on every start ; the schema 20 migration drops and recreates them, because their
# body changed (credits) and IF NOT EXISTS would keep the old one on an existing base.
FTS_TRIGGERS: dict[str, str] = {
    "tracks_fts_insert": f"""CREATE TRIGGER IF NOT EXISTS tracks_fts_insert AFTER INSERT ON tracks BEGIN
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT new.id, new.title, {_fts_artist('new')}, {_fts_album('new')};
END""",
    "tracks_fts_update": f"""CREATE TRIGGER IF NOT EXISTS tracks_fts_update AFTER UPDATE OF title, artist_id, album_id ON tracks BEGIN
    DELETE FROM tracks_fts WHERE rowid = old.id;
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT new.id, new.title, {_fts_artist('new')}, {_fts_album('new')};
END""",
    "tracks_fts_delete": """CREATE TRIGGER IF NOT EXISTS tracks_fts_delete AFTER DELETE ON tracks BEGIN
    DELETE FROM tracks_fts WHERE rowid = old.id;
END""",
    "tracks_fts_artist": f"""CREATE TRIGGER IF NOT EXISTS tracks_fts_artist AFTER UPDATE OF name ON artists BEGIN
    DELETE FROM tracks_fts WHERE rowid IN (SELECT id FROM tracks WHERE artist_id = new.id);
    INSERT INTO tracks_fts (rowid, title, artist, album)
    SELECT t.id, t.title, {_fts_artist('t')}, {_fts_album('t')}
    FROM tracks t WHERE t.artist_id = new.id;
END""",
    "tracks_fts_album": f"""CREATE TRIGGER IF NOT EXISTS tracks_fts_album AFTER UPDATE OF title ON albums BEGIN
    {_fts_refresh_album('new.id')}
END""",
    "tracks_fts_credit_insert": f"""CREATE TRIGGER IF NOT EXISTS tracks_fts_credit_insert AFTER INSERT ON album_credits BEGIN
    {_fts_refresh_album('new.album_id')}
END""",
    "tracks_fts_credit_delete": f"""CREATE TRIGGER IF NOT EXISTS tracks_fts_credit_delete AFTER DELETE ON album_credits BEGIN
    {_fts_refresh_album('old.album_id')}
END""",
}

SCHEMA += "\n" + ";\n\n".join(FTS_TRIGGERS.values()) + ";\n"

# Rows written before the index existed, and rows left behind by a restored or
# hand-edited database: fill the gaps once per start. Idempotent and cheap.
FTS_SYNC = f"""
INSERT INTO tracks_fts (rowid, title, artist, album)
SELECT t.id, t.title, {_fts_artist('t')}, {_fts_album('t')}
FROM tracks t
LEFT JOIN tracks_fts f ON f.rowid = t.id
WHERE f.rowid IS NULL;

DELETE FROM tracks_fts WHERE rowid NOT IN (SELECT id FROM tracks);
"""


def now_iso() -> str:
    """UTC timestamp, second precision, ISO 8601 with Z. Sorts lexicographically."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _open(path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    # Per-connection hygiene: every short-lived connection checkpoints the WAL early
    # (512 pages, about 2 MB) and leaves at most 16 MB behind once it is reset.
    conn.execute(f"PRAGMA wal_autocheckpoint = {WAL_AUTOCHECKPOINT}")
    conn.execute(f"PRAGMA journal_size_limit = {JOURNAL_SIZE_LIMIT}")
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
        conn.executescript(FTS_SYNC)
        if version < SCHEMA_VERSION:
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        _ensure_radar_playlist(conn)
        _ensure_imports_playlist(conn)
        conn.commit()
    finally:
        conn.close()
    check_integrity(path)


def quick_check(path: Path | str) -> list[str]:
    """Problems reported by PRAGMA quick_check; an empty list means the file is sound."""
    with connect(path) as conn:
        rows = conn.execute("PRAGMA quick_check").fetchall()
    return [str(row[0]) for row in rows if str(row[0]) != "ok"]


def check_integrity(path: Path | str) -> None:
    """Log a startup integrity check, once per database file, without blocking startup.

    quick_check reads the whole database: on a large library it must not delay the server.
    A daemon thread runs it and the outcome goes to the log.
    """
    key = str(Path(path).resolve())
    with _checked_lock:
        if key in _checked_paths:
            return
        _checked_paths.add(key)
    threading.Thread(target=_check_integrity_worker, args=(key,), name="melos-db-check",
                     daemon=True).start()


def _check_integrity_worker(path: str) -> None:
    try:
        problems = quick_check(path)
    except Exception as exc:  # noqa: BLE001 - a failed check must never take the server down
        log.warning("Contrôle d’intégrité de la base impossible : %s", exc)
        return
    if problems:
        log.warning("Contrôle d’intégrité de la base : %s", " ; ".join(problems[:5]))
    else:
        log.info("Contrôle d’intégrité de la base : ok")


def _migrate(conn: sqlite3.Connection, version: int) -> None:
    """Additive migrations for databases created by an earlier schema."""
    if version < 5:
        # Supprimer un titre ne doit pas effacer son écoute : le bilan annuel et l'historique
        # s'appuient dessus. La trace garde le titre et l'artiste au moment de l'écoute.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS plays_new (
                id          INTEGER PRIMARY KEY,
                track_id    INTEGER REFERENCES tracks(id) ON DELETE SET NULL,
                played_at   TEXT NOT NULL,
                seconds     REAL,
                completed   INTEGER NOT NULL DEFAULT 0,
                title       TEXT,
                artist      TEXT,
                duration    REAL
            )""")
        conn.execute("""
            INSERT OR IGNORE INTO plays_new (id, track_id, played_at, seconds, completed, title, artist, duration)
            SELECT p.id, p.track_id, p.played_at, p.seconds, p.completed, t.title, ar.name, t.duration
            FROM plays p
            LEFT JOIN tracks t ON t.id = p.track_id
            LEFT JOIN artists ar ON ar.id = t.artist_id""")
        conn.execute("DROP TABLE plays")
        # Une base rejouée depuis la version 0 peut porter déjà les déclencheurs du schéma 19, qui
        # nomment `plays` : SQLite refuserait le renommage. La migration 19 les repose ensuite.
        for name in PLAY_CONTEXT_TRIGGERS:
            conn.execute(f"DROP TRIGGER IF EXISTS {name}")
        conn.execute("ALTER TABLE plays_new RENAME TO plays")
        conn.execute("CREATE INDEX IF NOT EXISTS plays_track ON plays(track_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS plays_at ON plays(played_at)")

    if version < 7:
        # Les constats écrits avant la règle du 7 décembre 2026 venaient d'un refus trop strict :
        # tout clip officiel plus long que la piste d'album (jusqu'à +60 s chez PNL) était jugé
        # introuvable, et quinze titres de « Deux frères » se sont retrouvés grisés d'un coup.
        # Ces lignes-là ne valent rien : on vide la table, elle se remplira sur des absences réelles.
        conn.execute("DELETE FROM unavailable_tracks")
    if version < 8:
        # Un album s'aime désormais pour lui-même : aimer un morceau n'y ajoute plus son album.
        # Les bases existantes gardent leur bibliothèque telle qu'elle s'affichait : tout album qui
        # apparaissait (au moins un titre aimé) reste aimé, sans quoi la grille se viderait d'un coup.
        album_cols = {r[1] for r in conn.execute("PRAGMA table_info(albums)").fetchall()}
        if "liked" not in album_cols:
            conn.execute("ALTER TABLE albums ADD COLUMN liked INTEGER NOT NULL DEFAULT 0")
        if "liked_at" not in album_cols:
            conn.execute("ALTER TABLE albums ADD COLUMN liked_at TEXT")
        conn.execute(
            "UPDATE albums SET liked = 1, liked_at = COALESCE(created_at, ?) WHERE id IN "
            "(SELECT DISTINCT album_id FROM tracks WHERE liked = 1 AND album_id IS NOT NULL)",
            (now_iso(),))
    if version < 9:
        # Décision D1 du 7 décembre 2026 : les playlists à règles disparaissent de Melos. La table
        # part ; son compte est dit une fois à l’écran, sinon des playlists s’effaceraient en silence.
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'smart_playlists'").fetchone()
        if exists:
            removed = conn.execute("SELECT COUNT(*) FROM smart_playlists").fetchone()[0]
            conn.execute("DROP TABLE smart_playlists")
            if removed:
                # Import local : notices lit db, l’importer en tête de module bouclerait.
                from .notices import push
                if removed == 1:
                    message = ("Les playlists à règles n’existent plus dans Melos : 1 a été retirée. "
                               "Tes titres et tes autres playlists ne bougent pas.")
                else:
                    message = (f"Les playlists à règles n’existent plus dans Melos : "
                               f"{removed} ont été retirées. "
                               "Tes titres et tes autres playlists ne bougent pas.")
                push(conn, "smart_playlists_removed", message)
    if version < 10:
        # L’état des longs travaux quitte la mémoire seule (voir server.JobBoard). Le bloc SCHEMA
        # la déclare déjà pour toute base ouverte ; la migration la pose aussi pour rester vraie
        # seule, comme pour unavailable_tracks.
        conn.execute("CREATE TABLE IF NOT EXISTS jobs (name TEXT PRIMARY KEY, status TEXT NOT NULL, "
                     "state TEXT NOT NULL, updated_at TEXT NOT NULL)")
        # Garde-fou sans effet sur une base réelle : la migration 5 tourne aussi à la création
        # d’une base neuve, donc toute base du schéma 5 ou plus porte déjà la copie du titre,
        # de l’artiste et de la durée (vérifié sur le code publié, 0.3.5 à 0.3.16). Le bloc ne
        # sert qu’à une table construite à la main depuis le seul bloc SCHEMA.
        play_cols = {r[1] for r in conn.execute("PRAGMA table_info(plays)").fetchall()}
        for col, kind in (("title", "TEXT"), ("artist", "TEXT"), ("duration", "REAL")):
            if col not in play_cols:
                conn.execute(f"ALTER TABLE plays ADD COLUMN {col} {kind}")
    if version < 11:
        # Décision A10 du 7 décembre 2026 : le niveau sonore mesuré de chaque titre. Les bases
        # existantes partent sans mesure : le planificateur les remplira en tâche de fond.
        track_cols = {r[1] for r in conn.execute("PRAGMA table_info(tracks)").fetchall()}
        if "loudness" not in track_cols:
            conn.execute("ALTER TABLE tracks ADD COLUMN loudness REAL")
        if "loudness_at" not in track_cols:
            conn.execute("ALTER TABLE tracks ADD COLUMN loudness_at TEXT")
    if version < 12:
        # Recherche par paroles (schéma 12) : un index plein texte à part de tracks_fts, parce que
        # les paroles arrivent après le titre et changent sans que la ligne de `tracks` bouge.
        # `track_id` reste une colonne ordinaire (UNINDEXED) : on la lit, on ne la cherche pas.
        # Le même tokenizer que tracks_fts fait tomber les accents des deux côtés.
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS lyrics_fts USING fts5("
            "track_id UNINDEXED, text, tokenize = 'unicode61 remove_diacritics 2')")
        # Supprimer un titre emporte sa ligne d'index : aucun nettoyage à retenir ailleurs.
        conn.execute(
            "CREATE TRIGGER IF NOT EXISTS lyrics_fts_delete AFTER DELETE ON tracks BEGIN "
            "DELETE FROM lyrics_fts WHERE track_id = old.id; END")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(downloads)").fetchall()}
    for col in ("track_no", "disc_no", "year", "liked"):
        if col not in cols:
            # `liked` NULL (une ligne d'avant la colonne) laisse la source décider, voir dlqueue.
            conn.execute(f"ALTER TABLE downloads ADD COLUMN {col} INTEGER")
    # La bibliothèque se lit par les likes : un fichier importé y entre aimé. Les bases écrites
    # avant cette règle gardent leurs imports en liked = 0 et les verraient disparaître.
    # `liked_at` distingue un fichier jamais aimé d'un titre retiré de la bibliothèque, qui garde
    # la date de son dernier like : on ne ressuscite que les premiers.
    conn.execute("UPDATE tracks SET liked = 1, liked_at = COALESCE(liked_at, added_at) "
                 "WHERE source = 'import' AND COALESCE(liked, 0) = 0 AND liked_at IS NULL")
    conn.execute("CREATE TABLE IF NOT EXISTS unavailable_tracks (title_key TEXT NOT NULL, "
                 "artist_key TEXT NOT NULL, reference_duration REAL, checked_at TEXT NOT NULL, "
                 "PRIMARY KEY (title_key, artist_key))")
    if version < 13:
        # Une pochette choisie à la main ne se fait plus écraser par la réparation automatique, et
        # une playlist ou un mix porte sa propre image. Trois colonnes additives, rien à déplacer.
        album_cols = {r[1] for r in conn.execute("PRAGMA table_info(albums)").fetchall()}
        if "cover_locked" not in album_cols:
            conn.execute("ALTER TABLE albums ADD COLUMN cover_locked INTEGER NOT NULL DEFAULT 0")
        playlist_cols = {r[1] for r in conn.execute("PRAGMA table_info(playlists)").fetchall()}
        if "image" not in playlist_cols:
            conn.execute("ALTER TABLE playlists ADD COLUMN image TEXT")
        mix_cols = {r[1] for r in conn.execute("PRAGMA table_info(custom_mixes)").fetchall()}
        if "image" not in mix_cols:
            conn.execute("ALTER TABLE custom_mixes ADD COLUMN image TEXT")
    if version < 14:
        # Décision V7 du 7 décembre 2026 : les corrections faites dans Melos gagnent, les tags du
        # fichier ne remplissent que le vide. `edited` liste en JSON les champs corrigés à la main.
        track_cols = {r[1] for r in conn.execute("PRAGMA table_info(tracks)").fetchall()}
        if "edited" not in track_cols:
            conn.execute("ALTER TABLE tracks ADD COLUMN edited TEXT")
    if version < 15:
        # Lot A4 du 8 décembre 2026 : une écoute faite pendant que le Mac ne répond pas reste sur
        # l’appareil et repart à son retour, avec son heure réelle. L’appareil lui donne un
        # identifiant ; l’index unique fait qu’un envoi répété (la requête d’avant la coupure que
        # le Mac traite à son réveil, puis la même renvoyée par l’appareil) ne compte qu’une fois.
        # Additif : les écoutes déjà là gardent un identifiant vide, que l’index ignore.
        play_cols = {r[1] for r in conn.execute("PRAGMA table_info(plays)").fetchall()}
        if "client_id" not in play_cols:
            conn.execute("ALTER TABLE plays ADD COLUMN client_id TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS plays_client ON plays(client_id) "
                     "WHERE client_id IS NOT NULL")
    if version < 16:
        _migrate_follows_to_liked_artists(conn)
    if version < 17:
        # Masquer un titre depuis son album le retire des propositions (les quatre mix, la
        # découverte, la lecture au hasard) et le fait sauter quand on lance l’album. Écrite d’après
        # la structure : une base neuve a déjà la colonne.
        track_cols = {r[1] for r in conn.execute("PRAGMA table_info(tracks)").fetchall()}
        if "muted" not in track_cols:
            conn.execute("ALTER TABLE tracks ADD COLUMN muted INTEGER NOT NULL DEFAULT 0")
    if version < 18:
        # Retirer le like sort le titre de partout, sans effacer ni sa ligne ni son fichier : la
        # Corbeille le rend pendant trente jours. Le registre des découvertes, lui, vit dans les
        # réglages (`discoveries:proposed`) et ne se purge plus : aucune table à ajouter.
        track_cols = {r[1] for r in conn.execute("PRAGMA table_info(tracks)").fetchall()}
        if "removed_at" not in track_cols:
            conn.execute("ALTER TABLE tracks ADD COLUMN removed_at TEXT")
    if version < 19:
        _migrate_play_context(conn)
    if version < 20:
        _migrate_album_credits(conn)


def _migrate_album_credits(conn: sqlite3.Connection) -> None:
    """Schéma 20 (C-49) : les artistes principaux d’un album, et un index qui les connaît.

    La table et la vue viennent de SCHEMA, rejoué avant les migrations. Restent la colonne de
    l’album, et les déclencheurs de l’index : leur corps a changé, et IF NOT EXISTS garderait
    l’ancien sur une base existante. L’index est ensuite reconstruit d’un bloc ; les crédits
    eux-mêmes arrivent par la tâche de fond, album par album.
    """
    album_cols = {r[1] for r in conn.execute("PRAGMA table_info(albums)").fetchall()}
    if "credits_checked_at" not in album_cols:
        conn.execute("ALTER TABLE albums ADD COLUMN credits_checked_at TEXT")
    for name, sql in FTS_TRIGGERS.items():
        conn.execute(f"DROP TRIGGER IF EXISTS {name}")
        conn.execute(sql)
    conn.execute("DELETE FROM tracks_fts")
    conn.execute(
        f"INSERT INTO tracks_fts (rowid, title, artist, album) "
        f"SELECT t.id, t.title, {_fts_artist('t')}, {_fts_album('t')} FROM tracks t")


# Ce qui porte le contexte d’une écoute (schéma 19), et le déclencheur qui l’efface quand il disparaît.
_PLAY_CONTEXT_OWNERS = (("albums", "album"), ("playlists", "playlist"), ("custom_mixes", "custom-mix"))
PLAY_CONTEXT_TRIGGERS = tuple("plays_context_" + table for table, _ in _PLAY_CONTEXT_OWNERS)


def _migrate_play_context(conn: sqlite3.Connection) -> None:
    """Schéma 19 : l’écoute retient dans quoi on écoutait (accueil du 10 décembre 2026).

    « Reprendre » montre un album, une playlist ou un mix personnel écoutés, pas seulement des titres.
    `plays` ne connaissait que le titre : deux colonnes additives, `context_kind` (`album`,
    `playlist`, `custom-mix`) et `context_id`, NULL pour les écoutes d’avant et pour toute écoute
    faite hors de ces trois contextes. Aucune écoute n’est réécrite.

    La rétention suit l’objet : quand l’album, la playlist ou le mix disparaissent, par quelque
    chemin que ce soit (suppression, fusion, ménage des albums vides), leurs écoutes perdent le
    contexte et redeviennent des écoutes de titres. Sans ça, un identifiant réutilisé par SQLite
    ferait passer une playlist neuve pour une playlist écoutée hier. Les déclencheurs vivent ici et
    pas dans le bloc SCHEMA : ils lisent des colonnes que cette migration ajoute.
    """
    play_cols = {r[1] for r in conn.execute("PRAGMA table_info(plays)").fetchall()}
    if "context_kind" not in play_cols:
        conn.execute("ALTER TABLE plays ADD COLUMN context_kind TEXT")
    if "context_id" not in play_cols:
        conn.execute("ALTER TABLE plays ADD COLUMN context_id INTEGER")
    conn.execute("CREATE INDEX IF NOT EXISTS plays_context ON plays(context_kind, context_id)")
    for (table, kind), name in zip(_PLAY_CONTEXT_OWNERS, PLAY_CONTEXT_TRIGGERS):
        conn.execute(
            f"CREATE TRIGGER IF NOT EXISTS {name} AFTER DELETE ON {table} BEGIN "
            f"UPDATE plays SET context_kind = NULL, context_id = NULL "
            f"WHERE context_kind = '{kind}' AND context_id = old.id; END")


# Les sorties du Radar, rattachées à l’artiste aimé et non plus à un abonnement (schéma 16).
_RADAR_RELEASES_16 = """
    CREATE TABLE radar_releases_new (
    deezer_album_id  INTEGER PRIMARY KEY,
    artist_id        INTEGER REFERENCES artists(id) ON DELETE CASCADE,
    artist           TEXT,
    title            TEXT,
    release_date     TEXT,
    record_type      TEXT,
    cover_url        TEXT,
    track_count      INTEGER,
    queued_at        TEXT NOT NULL
)"""


def _migrate_follows_to_liked_artists(conn: sqlite3.Connection) -> None:
    """Schéma 16 : un abonnement au Radar devient un artiste aimé, et la table `follows` part.

    Décision du 9 décembre 2026 : aimer un artiste le met dans la bibliothèque et sous le Radar,
    un seul état que le Radar lit. Chaque abonnement garde sa date (`liked_at`), sa dernière
    sortie vue (`radar_release_date`) et son dernier passage (`radar_checked_at`). Un abonnement
    sans artiste local (suivi par son nom depuis le catalogue) reçoit sa fiche, retrouvée par
    identifiant de catalogue puis par nom, sinon créée sans titre. Les sorties déjà repérées
    passent à l’artiste : le Radar ne remet jamais en file un album qu’il a déjà vu.

    Écrite d’après la structure et non d’après le numéro : une base neuve passe ici aussi (sa
    version vaut 0) et n’a ni `follows` ni ancienne colonne `follow_id`.
    """
    from .models import name_key  # import local : models lit db

    artist_cols = {r[1] for r in conn.execute("PRAGMA table_info(artists)").fetchall()}
    for col, ddl in (("liked", "INTEGER NOT NULL DEFAULT 0"), ("liked_at", "TEXT"),
                     ("radar_release_date", "TEXT"), ("radar_checked_at", "TEXT")):
        if col not in artist_cols:
            conn.execute(f"ALTER TABLE artists ADD COLUMN {col} {ddl}")

    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    owner: dict[int, int] = {}  # follows.id -> artists.id
    if "follows" in tables:
        follows = conn.execute("SELECT * FROM follows ORDER BY created_at, id").fetchall()
        for f in follows:
            artist_id = f["artist_id"]
            if artist_id is not None and conn.execute(
                    "SELECT 1 FROM artists WHERE id = ?", (artist_id,)).fetchone() is None:
                artist_id = None
            if artist_id is None:
                found = conn.execute("SELECT id FROM artists WHERE deezer_id = ? ORDER BY id LIMIT 1",
                                     (f["deezer_id"],)).fetchone()
                key = name_key(f["name"])
                if found is None and key:
                    found = conn.execute("SELECT id FROM artists WHERE name_key = ?", (key,)).fetchone()
                if found is not None:
                    artist_id = int(found[0])
                else:
                    artist_id = int(conn.execute(
                        "INSERT INTO artists (name, name_key, deezer_id, image_url, created_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (f["name"], key or str(f["deezer_id"]), f["deezer_id"], f["picture"],
                         f["created_at"])).lastrowid)
            owner[int(f["id"])] = artist_id
            current = conn.execute(
                "SELECT liked, liked_at, radar_release_date, radar_checked_at FROM artists WHERE id = ?",
                (artist_id,)).fetchone()
            # Deux abonnements sur la même fiche : la date de suivi la plus ancienne, et les repères
            # les plus récents (un repère plus ancien ferait passer le catalogue pour des nouveautés).
            liked_at = min(d for d in (current["liked_at"] if current["liked"] else None,
                                       f["created_at"]) if d)
            release = max((d for d in (current["radar_release_date"], f["last_release_date"]) if d),
                          default=None)
            checked = max((d for d in (current["radar_checked_at"], f["last_checked_at"]) if d),
                          default=None)
            conn.execute(
                "UPDATE artists SET liked = 1, liked_at = ?, radar_release_date = ?, "
                "radar_checked_at = ?, deezer_id = ?, image_url = COALESCE(image_url, ?) WHERE id = ?",
                (liked_at, release, checked, f["deezer_id"], f["picture"], artist_id))

    release_cols = {r[1] for r in conn.execute("PRAGMA table_info(radar_releases)").fetchall()}
    if "follow_id" in release_cols:
        conn.execute(_RADAR_RELEASES_16)
        for r in conn.execute("SELECT * FROM radar_releases").fetchall():
            conn.execute(
                "INSERT INTO radar_releases_new (deezer_album_id, artist_id, artist, title, "
                "release_date, record_type, cover_url, track_count, queued_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (r["deezer_album_id"], owner.get(r["follow_id"]) if r["follow_id"] is not None else None,
                 r["artist"], r["title"], r["release_date"], r["record_type"], r["cover_url"],
                 r["track_count"], r["queued_at"]))
        conn.execute("DROP TABLE radar_releases")
        conn.execute("ALTER TABLE radar_releases_new RENAME TO radar_releases")
    if "follows" in tables:
        conn.execute("DROP TABLE follows")


def _ensure_radar_playlist(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT id FROM playlists WHERE kind = 'radar'").fetchone()
    if row is None:
        ts = now_iso()
        conn.execute(
            "INSERT INTO playlists (name, kind, description, created_at, updated_at) VALUES (?, 'radar', ?, ?, ?)",
            ("Radar", "Nouveautés des artistes suivis, gardées trente jours sans like.", ts, ts),
        )


def _ensure_imports_playlist(conn: sqlite3.Connection) -> None:
    """La liste « Importés » : une liste système, remplie par les fichiers venus d’un import.

    Elle n’a pas de lignes à elle (`playlist_tracks`) : son contenu est la requête des titres
    `source = 'import'` encore visibles, lue par `playlists.track_ids`. Rien ne s’y ajoute ni ne
    s’en retire à la main (décision du 10 décembre 2026).
    """
    row = conn.execute("SELECT id FROM playlists WHERE kind = 'imports'").fetchone()
    if row is None:
        ts = now_iso()
        conn.execute(
            "INSERT INTO playlists (name, kind, description, created_at, updated_at) "
            "VALUES (?, 'imports', NULL, ?, ?)",
            ("Importés", ts, ts),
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
