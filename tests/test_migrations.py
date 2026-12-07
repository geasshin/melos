"""Chaque schéma de Melos migre vers le courant sans perte.

Les fichiers `fixtures/schemas/vN.sql` sont le DDL de `melos/db.py` au moment où
`SCHEMA_VERSION` valait N, recopié de l’historique Git (le commit source est en tête de
chaque fichier). Un test par version : on crée la base de cette version, on y pose des
lignes représentatives, on appelle `melos.db.init`, puis on vérifie que rien n’a disparu,
que les valeurs sont intactes et que les effets propres à chaque migration ont eu lieu.

Les tables semées ici sont celles de la bibliothèque et de ses dépendances directes
(artistes, albums, titres, écoutes, playlists, réglages, téléchargements, artistes suivis,
constats d’absence). Une migration future qui purgera une autre table devra étendre ce
fichier : la comparaison porte sur ces tables-là, pas sur toutes.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from melos import db

SCHEMA_DIR = Path(__file__).resolve().parent / "fixtures" / "schemas"

# Un fichier par version, et seulement les versions que le code sait encore recevoir :
# une base plus récente que SCHEMA_VERSION n’est jamais rétrogradée.
VERSIONS = [
    (int(match.group(1)), path)
    for path in sorted(SCHEMA_DIR.glob("v*.sql"))
    if (match := re.fullmatch(r"v(\d+)", path.stem)) and int(match.group(1)) <= db.SCHEMA_VERSION
]

ADDED_1 = "2026-11-01T10:00:00Z"
ADDED_2 = "2026-11-01T10:05:00Z"
ADDED_3 = "2026-11-02T09:00:00Z"
ADDED_4 = "2026-11-02T09:05:00Z"
ADDED_5 = "2026-11-03T12:00:00Z"
LIKED_1 = "2026-11-01T10:01:00Z"
LIKED_4 = "2026-11-02T09:06:00Z"
LIKED_5 = "2026-11-03T12:01:00Z"

# (titre, chemin, artiste, album, source, liked, liked_at, added_at, durée)
TRACKS = [
    ("Bruxelles", "music/angele/brol/01-bruxelles.m4a", 1, 1, "import", 1, LIKED_1, ADDED_1, 214.7),
    ("Bruxelles je t’aime", "music/angele/brol/02-bruxelles-je-taime.m4a", 1, 1, "import", 0, None, ADDED_2, 219.0),
    ("Djadja", "music/aya/nakamura/01-djadja.m4a", 2, 2, "download", 0, None, ADDED_3, 171.0),
    ("Copines", "music/aya/nakamura/02-copines.m4a", 2, 2, "import", 0, LIKED_4, ADDED_4, 183.4),
    ("Solo", "music/aya/solo.m4a", 2, None, "import", 1, LIKED_5, ADDED_5, 205.2),
]

PLAYS = [
    (1, "2026-11-02T21:00:00Z", 210.5, 1),
    (2, "2026-11-03T08:30:00Z", 42.0, 0),
]


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _insert(conn: sqlite3.Connection, table: str, values: dict[str, Any]) -> None:
    """Insert only the columns this version knows: the DDL grew over time."""
    known = _columns(conn, table)
    cols = [name for name in values if name in known]
    conn.execute(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
        [values[name] for name in cols],
    )


def _build_version(path: Path, version: int) -> None:
    """Create a database as version `version` left it, then fill it with representative rows."""
    conn = _connect(path)
    try:
        conn.executescript((SCHEMA_DIR / f"v{version}.sql").read_text(encoding="utf-8"))
        conn.execute(f"PRAGMA user_version = {version}")

        for index, name in enumerate(("Angèle", "Aya Nakamura"), 1):
            _insert(conn, "artists", {"id": index, "name": name,
                                      "name_key": name.casefold().replace("è", "e"),
                                      "created_at": ADDED_1})
        for index, (title, key, artist_id) in enumerate(
                (("Brol", "brol", 1), ("Nakamura", "nakamura", 2)), 1):
            _insert(conn, "albums", {"id": index, "title": title, "title_key": key,
                                     "artist_id": artist_id, "year": 2017 + index,
                                     "created_at": ADDED_1,
                                     # Une base d’avant le schéma 8 n’a pas la colonne : la migration l’ajoute.
                                     "liked": 0, "liked_at": None})
        for index, (title, track_path, artist_id, album_id, source, liked, liked_at, added_at,
                    duration) in enumerate(TRACKS, 1):
            _insert(conn, "tracks", {
                "id": index, "title": title, "artist_id": artist_id, "artist_credit": None,
                "album_id": album_id, "track_no": index, "disc_no": 1, "year": 2018,
                "duration": duration, "path": track_path, "size": 4_200_000,
                "mime": "audio/mp4", "source": source, "managed": 0, "liked": liked,
                "liked_at": liked_at, "play_count": index - 1, "added_at": added_at,
                "mtime": 1_760_000_000.0,
            })
        for play_id, (track_id, played_at, seconds, completed) in enumerate(PLAYS, 1):
            track = TRACKS[track_id - 1]
            _insert(conn, "plays", {
                "id": play_id, "track_id": track_id, "played_at": played_at,
                "seconds": seconds, "completed": completed,
                # Présentes depuis le schéma 5 seulement : la migration les remplit avant.
                "title": track[0], "artist": "Angèle", "duration": track[8],
            })
        _insert(conn, "playlists", {"id": 1, "name": "Dimanche", "kind": "user",
                                    "description": "Trois titres", "created_at": ADDED_1,
                                    "updated_at": ADDED_2})
        for position, track_id in enumerate((1, 3, 5), 1):
            _insert(conn, "playlist_tracks", {"playlist_id": 1, "track_id": track_id,
                                              "position": position, "added_at": ADDED_2})
        _insert(conn, "downloads", {"id": 1, "status": "done", "source": "search",
                                    "query": "djadja aya nakamura", "title": "Djadja",
                                    "artist": "Aya Nakamura", "album": "Nakamura",
                                    "duration": 171.0, "ref_duration": 171.0,
                                    "thumbnail": None, "progress": 1.0, "error": None,
                                    "track_id": 3, "attempts": 1, "created_at": ADDED_3,
                                    "updated_at": ADDED_3})
        _insert(conn, "follows", {"id": 1, "artist_id": 2, "name": "Aya Nakamura",
                                  "deezer_id": 5_341_102, "created_at": ADDED_1})
        _insert(conn, "settings", {"key": "music_dir", "value": '"/Users/partage/Musique"'})
        _insert(conn, "settings", {"key": "lan_access", "value": "false"})
        if "unavailable_tracks" in {row[0] for row in
                                    conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}:
            _insert(conn, "unavailable_tracks", {"title_key": "copines", "artist_key": "aya nakamura",
                                                 "reference_duration": 183.4, "checked_at": ADDED_4})
        conn.commit()
    finally:
        conn.close()


def _snapshot(path: Path) -> dict[str, list[tuple]]:
    """Every seeded table, as rows: what must still be there after init()."""
    conn = _connect(path)
    try:
        tables = ("artists", "albums", "tracks", "plays", "playlist_tracks", "settings",
                  "downloads", "follows", "unavailable_tracks")
        return {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table}")]
                for table in tables if table in {r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'")}}
    finally:
        conn.close()


@pytest.mark.parametrize("version,schema", VERSIONS, ids=[f"v{version}" for version, _ in VERSIONS])
def test_migration_keeps_every_row_and_every_value(tmp_path: Path, version: int, schema: Path) -> None:
    path = tmp_path / "melos.db"
    _build_version(path, version)
    before = _snapshot(path)

    db.init(path)

    conn = _connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION

        # Les tables ajoutées depuis, et la colonne du schéma 8.
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"unavailable_tracks", "tracks_fts", "settings", "jobs"} <= tables
        assert "smart_playlists" not in tables  # schéma 9 : les playlists à règles n’existent plus
        assert {"liked", "liked_at"} <= _columns(conn, "albums")
        assert {"track_no", "disc_no", "year", "liked"} <= _columns(conn, "downloads")

        # Aucune ligne perdue, colonne par colonne.
        after = _snapshot(path)
        for table, rows in before.items():
            if table == "unavailable_tracks":
                continue  # vidée avant le schéma 7, vérifié plus bas
            kept = len(after[table])
            if table == "albums":
                assert kept == len(rows)
            else:
                assert kept == len(rows), table

        # Les titres : titre, chemin, source, date d’ajout et durée intacts.
        tracks = {row["id"]: row for row in conn.execute("SELECT * FROM tracks")}
        assert set(tracks) == {index for index in range(1, len(TRACKS) + 1)}
        for index, (title, track_path, _, _, source, _, _, added_at, duration) in enumerate(TRACKS, 1):
            row = tracks[index]
            assert row["title"] == title
            assert row["path"] == track_path
            assert row["source"] == source
            assert row["added_at"] == added_at
            assert row["duration"] == pytest.approx(duration)

        # Les likes : un import jamais aimé entre dans la bibliothèque, un titre retiré à la
        # main (liked_at posé, liked = 0) n’y revient pas, un téléchargement suit sa ligne.
        assert tracks[1]["liked"] == 1
        assert tracks[1]["liked_at"] == LIKED_1
        assert tracks[2]["liked"] == 1, "un fichier importé jamais aimé doit entrer aimé"
        assert tracks[2]["liked_at"] == ADDED_2, "il prend la date de son ajout"
        assert tracks[3]["liked"] == 0, "un téléchargement jamais aimé reste hors de la bibliothèque"
        assert tracks[3]["liked_at"] is None
        assert tracks[4]["liked"] == 0, "un titre retiré à la main ne doit pas être ressuscité"
        assert tracks[4]["liked_at"] == LIKED_4, "la date du dernier like est conservée"
        assert tracks[5]["liked"] == 1
        assert tracks[5]["liked_at"] == LIKED_5

        # Les écoutes gardent une copie du titre, de l’artiste et de la durée (schéma 5).
        plays = conn.execute("SELECT * FROM plays ORDER BY id").fetchall()
        assert [play["track_id"] for play in plays] == [1, 2]
        assert [play["played_at"] for play in plays] == ["2026-11-02T21:00:00Z", "2026-11-03T08:30:00Z"]
        play_columns = _columns(conn, "plays")
        # Schéma 10 : le bloc SCHEMA ne déclarait pas cette copie, donc une base neuve ne l’avait
        # pas alors qu’une base migrée depuis v4 l’avait. Après migration, les deux se rejoignent.
        assert {"title", "artist", "duration"} <= play_columns
        for play, track_id in zip(plays, (1, 2)):
            track = TRACKS[track_id - 1]
            if version < 5:
                # Reconstruite par la migration du schéma 5, qui recopie le titre depuis `tracks`.
                assert play["title"] == track[0]
                assert play["artist"] == "Angèle"
                assert play["duration"] == pytest.approx(track[8])
            else:
                # Cette version ne déclarait pas ces colonnes : il n’y a rien à recopier.
                assert play["title"] is None
                assert play["artist"] is None
                assert play["duration"] is None
            assert play["played_at"] and play["seconds"] is not None

        # Les albums aimés (schéma 8) : la migration fige ce que la bibliothèque affichait.
        albums = {row["id"]: row for row in conn.execute("SELECT * FROM albums")}
        assert albums[1]["title"] == "Brol"
        assert albums[2]["title"] == "Nakamura"
        if version < 8:
            assert albums[1]["liked"] == 1, "un album qui a un titre aimé reste aimé"
            assert albums[1]["liked_at"] is not None
            assert albums[2]["liked"] == 0, "un album sans titre aimé ne devient pas aimé"
            assert albums[2]["liked_at"] is None
        else:
            # Déjà au schéma courant : aucune migration ne rejoue, les likes restent tels quels.
            assert albums[1]["liked"] == 0 and albums[2]["liked"] == 0

        # Les constats d’absence d’avant le schéma 7 venaient d’un refus trop strict (schéma 7).
        unavailable = conn.execute("SELECT COUNT(*) FROM unavailable_tracks").fetchone()[0]
        if version < 7:
            assert unavailable == 0, "les constats d’avant le schéma 7 sont effacés"
        else:
            assert unavailable == 1, "un constat écrit depuis le schéma 7 est conservé"

        # Les playlists gardent leurs titres ; le Radar est créé au premier démarrage.
        assert conn.execute("SELECT COUNT(*) FROM playlists WHERE kind = 'user'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM playlists WHERE kind = 'radar'").fetchone()[0] == 1
        assert [row[0] for row in conn.execute(
            "SELECT track_id FROM playlist_tracks WHERE playlist_id = 1 ORDER BY position")] == [1, 3, 5]
        assert conn.execute("SELECT name FROM playlists WHERE id = 1").fetchone()[0] == "Dimanche"

        # Les réglages sont des valeurs JSON, pas des chaînes réécrites.
        assert conn.execute("SELECT value FROM settings WHERE key = 'music_dir'").fetchone()[0] \
            == '"/Users/partage/Musique"'
        assert db.get_setting(conn, "lan_access") is False

        # L’index plein texte existe et trouve les titres, même pour un schéma d’avant l’index.
        assert conn.execute("SELECT COUNT(*) FROM tracks_fts").fetchone()[0] == len(TRACKS)
        found = [row[0] for row in conn.execute(
            "SELECT rowid FROM tracks_fts WHERE tracks_fts MATCH ? ORDER BY rowid", ('"bruxelles"*',))]
        assert found == [1, 2]
    finally:
        conn.close()


@pytest.mark.parametrize("version,schema", VERSIONS, ids=[f"v{version}" for version, _ in VERSIONS])
def test_second_init_changes_nothing(tmp_path: Path, version: int, schema: Path) -> None:
    path = tmp_path / "melos.db"
    _build_version(path, version)
    db.init(path)
    first = _dump(path)

    db.init(path)

    assert _dump(path) == first


def _dump(path: Path) -> dict[str, Any]:
    """Tout le contenu lisible, pour comparer deux états sans se soucier de l’ordre."""
    conn = _connect(path)
    try:
        shadows = ("_data", "_idx", "_content", "_docsize", "_config")
        tables = sorted(row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
            if not row[0].endswith(shadows))
        content: dict[str, Any] = {}
        for table in tables:
            cols = sorted(_columns(conn, table))
            rows = [tuple(row) for row in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")]
            content[table] = sorted(rows, key=repr)
        content["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
        content["schema"] = sorted(row[0] for row in conn.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL"))
        return content
    finally:
        conn.close()
