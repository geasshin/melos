"""Chaque schéma de Melos migre vers le courant sans perte.

Les fichiers `fixtures/schemas/vN.sql` sont la structure d’une base réelle de la version N. Ceux
de 1 à 8 viennent de l’historique Git (le commit source est en tête de chaque fichier) : le bloc
SCHEMA de l’époque, corrigé pour la table `plays` des versions 5 à 8, que la migration 5 reconstruit
aussi à la création d’une base neuve (vérifié le 7 décembre en lançant `db.init` sur chaque commit
source : c’est le seul écart) ; celui de 13 est le DDL d’une base neuve, extrait de `sqlite_master`
et non recopié à la main (voir `test_the_current_reference_base_is_a_fresh_database`), et ceux de
14, 15 et 16 sont fabriqués de la même façon.
Un test par version : on crée la base de cette version, on y pose des lignes représentatives,
on appelle `melos.db.init`, puis on vérifie que rien n’a disparu, que les valeurs sont intactes
et que les effets propres à chaque migration ont eu lieu.

La référence du schéma courant est là pour la migration suivante : `v16.sql` est une base
telle que `db.init` la laisse, et `test_a_later_migration_applies_to_the_reference_base`
prouve qu’un `version < 17` s’y applique sans perte.

Le schéma 16 fait disparaître une table : les abonnements du Radar (`follows`) deviennent des
artistes aimés. Le jeu de lignes y pose deux abonnements, l’un rattaché à une fiche, l’autre suivi
par son seul nom, et vérifie que chacun garde sa date de suivi et sa dernière sortie vue. Pour l’ajouter après avoir posé
`SCHEMA_VERSION = N` : fabriquer une base par `melos.db.init`, puis écrire dans `vN.sql` les
lignes `SELECT type, name, sql FROM sqlite_master`, moins les index automatiques (`sqlite_%`)
et les tables d’ombre des index plein texte (`_data`, `_idx`, `_content`, `_docsize`,
`_config`), que SQLite recrée avec leur table virtuelle.

Les schémas 9 à 12 sont nés et morts dans la vague de la feuille de route, sans version
publiée : aucune base réelle ne peut s’y trouver, d’où le trou dans les fichiers.

Les tables semées ici sont celles de la bibliothèque et de ses dépendances directes
(artistes, albums, titres, écoutes, playlists, réglages, téléchargements, artistes suivis,
constats d’absence), plus, pour le schéma 13 seulement, ce que les schémas 10 à 13 ont apporté
(travaux, mixes, mixes personnels, sorties du Radar, état du lecteur, index des paroles). Une
migration future qui purgera une autre table devra étendre ce fichier : la comparaison porte
sur ces tables-là, pas sur toutes.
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
# une base plus récente que SCHEMA_VERSION n’est jamais rétrogradée. L’ordre est numérique,
# sinon v13 passerait entre v1 et v2.
VERSIONS = sorted(
    (
        (int(match.group(1)), path)
        for path in SCHEMA_DIR.glob("v*.sql")
        if (match := re.fullmatch(r"v(\d+)", path.stem)) and int(match.group(1)) <= db.SCHEMA_VERSION
    ),
    key=lambda item: item[0],
)

ADDED_1 = "2026-11-01T10:00:00Z"
ADDED_2 = "2026-11-01T10:05:00Z"
ADDED_3 = "2026-11-02T09:00:00Z"
ADDED_4 = "2026-11-02T09:05:00Z"
ADDED_5 = "2026-11-03T12:00:00Z"
LIKED_1 = "2026-11-01T10:01:00Z"
LIKED_4 = "2026-11-02T09:06:00Z"
LIKED_5 = "2026-11-03T12:01:00Z"
FOLLOW_RELEASE = "2026-10-17"
FOLLOW_CHECKED = "2026-11-04T06:00:00Z"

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


def _seed_current(conn: sqlite3.Connection) -> None:
    """Les lignes qu’une base des schémas 13 et 14 porte et qu’aucune version antérieure ne connaissait.

    Elles servent à prouver qu’une migration d’après les laisse passer telles quelles : image
    d’une playlist et d’un mix, pochette choisie à la main, niveau sonore mesuré (et mesuré sans
    résultat), état d’un travail, paroles indexées, morceau d’un mix, sortie du Radar, état du
    lecteur.
    """
    conn.execute("UPDATE albums SET cover_locked = 1 WHERE id = 1")
    # Une base du schéma 13 ne contient pas d’import jamais aimé : le code le pose aimé à
    # l’entrée. La règle de rattrapage reste donc sans effet, et la ligne doit traverser intacte.
    conn.execute("UPDATE tracks SET liked = 1, liked_at = ? WHERE id = 2", (ADDED_2,))
    conn.execute("UPDATE tracks SET loudness = -9.4, loudness_at = ? WHERE id = 1", (ADDED_5,))
    conn.execute("UPDATE tracks SET loudness_at = ? WHERE id = 2", (ADDED_5,))
    conn.execute("UPDATE playlists SET image = ? WHERE id = 1", ("pochettes/dimanche.jpg",))
    _insert(conn, "custom_mixes", {"id": 1, "name": "Soirée", "image": "pochettes/soiree.jpg",
                                   "created_at": ADDED_1})
    for artist_id in (1, 2):
        _insert(conn, "custom_mix_artists", {"mix_id": 1, "artist_id": artist_id})
    _insert(conn, "mixes", {"id": 1, "day": "2026-11-03", "slot": 0, "kind": "daily",
                            "name": "Matin", "subtitle": None, "seed_artist_id": 1,
                            "track_ids": "[1, 2]", "created_at": ADDED_5})
    _insert(conn, "jobs", {"name": "radar", "status": "done", "state": "{}",
                           "updated_at": ADDED_5})
    # `follow_id` jusqu’au schéma 15, `artist_id` depuis le 16 : `_insert` garde la colonne connue.
    _insert(conn, "radar_releases", {"deezer_album_id": 9_001, "follow_id": 1, "artist_id": 2,
                                     "artist": "Aya Nakamura", "title": "Nakamura",
                                     "release_date": "2026-11-01", "record_type": "album",
                                     "cover_url": None, "track_count": 12, "queued_at": ADDED_5})
    _insert(conn, "player_state", {"id": 1, "state": '{"track_id": 1}', "updated_at": ADDED_5})
    _insert(conn, "lyrics_fts", {"track_id": 1, "text": "Bruxelles, je t’aime"})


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
        if version < 16:
            _insert(conn, "follows", {"id": 1, "artist_id": 2, "name": "Aya Nakamura",
                                      "deezer_id": 5_341_102, "last_release_date": FOLLOW_RELEASE,
                                      "last_checked_at": FOLLOW_CHECKED, "created_at": ADDED_1})
            # Suivi par son nom depuis le catalogue, sans fiche locale : la migration lui en donne une.
            _insert(conn, "follows", {"id": 2, "artist_id": None, "name": "Astre Nord",
                                      "deezer_id": 900_042, "picture": "https://e-cdns-images.dzcdn.net/a.jpg",
                                      "last_release_date": "2025-10-03", "created_at": ADDED_3})
        else:
            conn.execute("UPDATE artists SET liked = 1, liked_at = ?, deezer_id = ?, "
                         "radar_release_date = ?, radar_checked_at = ? WHERE id = 2",
                         (ADDED_1, 5_341_102, FOLLOW_RELEASE, FOLLOW_CHECKED))
        _insert(conn, "settings", {"key": "music_dir", "value": '"/Users/partage/Musique"'})
        _insert(conn, "settings", {"key": "lan_access", "value": "false"})
        if "unavailable_tracks" in {row[0] for row in
                                    conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}:
            _insert(conn, "unavailable_tracks", {"title_key": "copines", "artist_key": "aya nakamura",
                                                 "reference_duration": 183.4, "checked_at": ADDED_4})
        if version >= 13:
            _seed_current(conn)
        if version >= 14:
            # Un champ déjà corrigé à la main traverse la migration sans bouger.
            conn.execute("UPDATE tracks SET edited = ? WHERE id = 1", ('["title"]',))
        conn.commit()
    finally:
        conn.close()


def _snapshot(path: Path) -> dict[str, list[tuple]]:
    """Every seeded table, as rows: what must still be there after init()."""
    conn = _connect(path)
    try:
        tables = ("artists", "albums", "tracks", "plays", "playlist_tracks", "settings",
                  "downloads", "follows", "unavailable_tracks", "custom_mixes",
                  "custom_mix_artists", "mixes", "jobs", "player_state", "radar_releases")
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
            if table == "follows":
                continue  # devenue les artistes aimés (schéma 16), vérifié plus bas
            kept = len(after[table])
            if table == "artists" and version < 16:
                # L’abonnement suivi par son seul nom reçoit sa fiche.
                assert kept == len(rows) + 1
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
        assert {"title", "artist", "duration"} <= play_columns
        for play, track_id in zip(plays, (1, 2)):
            track = TRACKS[track_id - 1]
            # Avant le schéma 5, la migration reconstruit la table et recopie le titre depuis
            # `tracks` ; à partir du 5, une base réelle porte déjà la copie (la migration 5 tourne
            # aussi à la création d’une base neuve) et rien ne la réécrit.
            assert play["title"] == track[0]
            assert play["artist"] == "Angèle"
            assert play["duration"] == pytest.approx(track[8])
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

        # Schéma 11 : le niveau sonore mesuré, et « mesuré sans résultat » (loudness_at seul).
        assert {"loudness", "loudness_at"} <= _columns(conn, "tracks")
        # Schéma 14 : les champs corrigés à la main, vides sur une base qui migre, gardés sur v14.
        assert "edited" in _columns(conn, "tracks")
        if version >= 14:
            assert tracks[1]["edited"] == '["title"]', "un champ marqué traverse la migration"
        else:
            assert tracks[1]["edited"] is None, "une base d’avant le schéma 14 n’a rien de marqué"
        # Schéma 15 : l’identifiant qu’un appareil donne à une écoute, vide sur les écoutes déjà là,
        # et l’index unique qui refuse le second envoi de la même écoute.
        assert "client_id" in _columns(conn, "plays")
        assert all(row["client_id"] is None for row in conn.execute("SELECT client_id FROM plays"))
        index = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'plays_client'").fetchone()
        assert index is not None and "UNIQUE" in index[0]
        # Schéma 13 : la pochette verrouillée, l’image d’une playlist et d’un mix.
        assert "cover_locked" in _columns(conn, "albums")
        assert "image" in _columns(conn, "playlists")
        assert "image" in _columns(conn, "custom_mixes")
        if version >= 13:
            # Une base du schéma 13 porte déjà ces valeurs : elles traversent la migration.
            assert tracks[1]["loudness"] == pytest.approx(-9.4)
            assert tracks[1]["loudness_at"] == ADDED_5
            assert tracks[2]["loudness"] is None and tracks[2]["loudness_at"] == ADDED_5
            assert albums[1]["cover_locked"] == 1
            assert conn.execute("SELECT image FROM playlists WHERE id = 1").fetchone()[0] \
                == "pochettes/dimanche.jpg"
            assert conn.execute("SELECT image FROM custom_mixes WHERE id = 1").fetchone()[0] \
                == "pochettes/soiree.jpg"
        else:
            # Ajoutées vides par les migrations 11 et 13.
            assert tracks[1]["loudness"] is None and tracks[1]["loudness_at"] is None
            assert albums[1]["cover_locked"] == 0
            assert conn.execute("SELECT image FROM playlists WHERE id = 1").fetchone()[0] is None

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

        # Schémas 10 à 13 : l’état d’un travail, les paroles indexées, les mixes et le Radar
        # gardent leurs lignes ; le jeu de référence v13 les a posées, une base plus ancienne
        # les découvre vides.
        seeded = 1 if version >= 13 else 0
        for table in ("jobs", "mixes", "radar_releases", "player_state", "lyrics_fts"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == seeded, table
        assert conn.execute("SELECT COUNT(*) FROM custom_mix_artists").fetchone()[0] == 2 * seeded

        # Schéma 16 : les abonnements du Radar sont des artistes aimés, avec leur date de suivi et
        # leur dernière sortie vue ; la table `follows` n’existe plus.
        assert "follows" not in tables
        assert {"liked", "liked_at", "radar_release_date", "radar_checked_at"} <= _columns(conn, "artists")
        artists = {row["name"]: row for row in conn.execute("SELECT * FROM artists")}
        aya = artists["Aya Nakamura"]
        assert aya["liked"] == 1 and aya["liked_at"] == ADDED_1, "la date de suivi devient la date du cœur"
        assert aya["radar_release_date"] == FOLLOW_RELEASE, "la dernière sortie vue est gardée"
        assert aya["radar_checked_at"] == FOLLOW_CHECKED
        assert aya["deezer_id"] == 5_341_102
        assert artists["Angèle"]["liked"] == 0, "un artiste jamais suivi n’est pas aimé"
        if version < 16:
            astre = artists["Astre Nord"]
            assert astre["liked"] == 1 and astre["liked_at"] == ADDED_3
            assert astre["deezer_id"] == 900_042 and astre["radar_release_date"] == "2025-10-03"
            assert astre["image_url"] == "https://e-cdns-images.dzcdn.net/a.jpg"
            assert astre["name_key"] == "astre nord"
        if version >= 13:
            # La sortie déjà repérée suit l’artiste : le Radar ne la remettra pas en file.
            assert [tuple(r) for r in conn.execute(
                "SELECT deezer_album_id, artist_id FROM radar_releases")] == [(9_001, aya["id"])]
        assert "artist_id" in _columns(conn, "radar_releases")
        assert "follow_id" not in _columns(conn, "radar_releases")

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


SHADOW_TABLES = ("_data", "_idx", "_content", "_docsize", "_config")


def _schema(path: Path) -> dict[str, Any]:
    """Les objets d’une base, normalisés : ce qu’elle doit avoir, sans son contenu.

    Les index automatiques (`sqlite_%`) et les tables d’ombre des index plein texte sont laissés
    de côté : SQLite les recrée avec la table virtuelle, ils ne disent rien de plus.
    """
    conn = _connect(path)
    try:
        objects: dict[tuple[str, str], str] = {}
        for kind, name, statement in conn.execute(
                "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
                "ORDER BY name"):
            if name.endswith(SHADOW_TABLES):
                continue
            objects[(kind, name)] = " ".join((statement or "").split())
        columns = {
            name: [tuple(row)[1:] for row in conn.execute(f"PRAGMA table_info({name})")]
            for kind, name in objects if kind == "table"
        }
        return {"objects": objects, "columns": columns}
    finally:
        conn.close()


def _schema_problems(expected: dict[str, Any], seen: dict[str, Any]) -> list[str]:
    """Ce qui manque, ce qui est en trop, ce qui diffère, nommé objet par objet."""
    problems = []
    for kind, name in sorted(set(expected["objects"]) - set(seen["objects"])):
        problems.append(f"objet absent {kind} {name}")
    for kind, name in sorted(set(seen["objects"]) - set(expected["objects"])):
        problems.append(f"objet en trop {kind} {name}")
    for table in sorted(set(expected["columns"]) | set(seen["columns"])):
        left = {row[0]: row[1:] for row in expected["columns"].get(table, [])}
        right = {row[0]: row[1:] for row in seen["columns"].get(table, [])}
        for column in sorted(set(left) - set(right)):
            problems.append(f"colonne absente {table}.{column}")
        for column in sorted(set(right) - set(left)):
            problems.append(f"colonne en trop {table}.{column}")
        for column in sorted(set(left) & set(right)):
            if left[column] != right[column]:
                problems.append(f"colonne différente {table}.{column} : "
                                f"{left[column]} != {right[column]}")
    for kind, name in sorted(set(expected["objects"]) & set(seen["objects"])):
        if expected["objects"][(kind, name)] != seen["objects"][(kind, name)]:
            problems.append(f"sql différent {kind} {name}")
    return problems


def _contents(path: Path) -> dict[str, tuple[list[str], list[dict[str, Any]]]]:
    """Les lignes de chaque table, par nom de colonne : ce qu’une migration ne doit pas emporter."""
    conn = _connect(path)
    try:
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name") if not row[0].endswith(SHADOW_TABLES)]
        content = {}
        for table in tables:
            columns = sorted(_columns(conn, table))
            rows = [dict(row) for row in conn.execute(f"SELECT {', '.join(columns)} FROM {table}")]
            content[table] = (columns, sorted(rows, key=repr))
        return content
    finally:
        conn.close()


def test_every_schema_in_service_has_its_reference_base() -> None:
    """Le schéma courant a son fichier de référence, sinon la migration suivante n’est
    éprouvable que sur des bases neuves, c’est-à-dire jamais sur une base qui existe."""
    versions = [version for version, _ in VERSIONS]
    assert versions == sorted(set(versions))
    assert db.SCHEMA_VERSION in versions, (
        f"pas de fixtures/schemas/v{db.SCHEMA_VERSION}.sql : fabriquer la référence du schéma "
        "courant avant de poser cette version (recette en tête de ce fichier)")


def test_the_current_reference_base_is_a_fresh_database(tmp_path: Path) -> None:
    """Le fichier du schéma courant recrée exactement la base que `db.init` fabrique aujourd’hui.

    C’est la vérification qui a servi à fabriquer `v13.sql` (égalité stricte de `sqlite_master`
    entre la base neuve et la base reconstruite) ; elle reste dans la suite pour que la référence
    ne dérive pas du code quand le bloc SCHEMA change sans être régénéré.
    """
    fresh = tmp_path / "neuve.db"
    db.init(fresh)

    reference = tmp_path / "reference.db"
    statement = SCHEMA_DIR / f"v{db.SCHEMA_VERSION}.sql"
    assert statement.exists(), f"{statement.name} manque pour le schéma {db.SCHEMA_VERSION}"
    conn = _connect(reference)
    try:
        conn.executescript(statement.read_text(encoding="utf-8"))
    finally:
        conn.close()
    db.init(reference)  # une base déjà au schéma courant traverse l’initialisation sans changer

    problems = _schema_problems(_schema(fresh), _schema(reference))
    assert problems == [], ("le DDL de référence ne recrée pas une base neuve : "
                            + " ; ".join(problems))


def test_a_later_migration_applies_to_the_reference_base(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """La référence sert à ça : la migration suivante s’y applique sans perdre une ligne.

    Une base du schéma courant, un `version < 14` factice qui ajoute une colonne et la remplit,
    puis `melos.db.init` : la colonne arrive, le jeu de référence est intact, rien n’est
    dupliqué, et une seconde initialisation ne rejoue rien.
    """
    path = tmp_path / "melos.db"
    _build_version(path, db.SCHEMA_VERSION)
    before = _contents(path)
    assert before["playlists"][1] and before["tracks"][1] and before["lyrics_fts"][1], \
        "le jeu de référence doit être garni, sinon le test ne prouve rien"
    existing_playlists = {row["id"] for row in before["playlists"][1]}

    next_version = db.SCHEMA_VERSION + 1
    real_migrate = db._migrate

    def migrate(conn: sqlite3.Connection, version: int) -> None:
        real_migrate(conn, version)
        if version < next_version:
            conn.execute("ALTER TABLE playlists ADD COLUMN pinned_at TEXT")
            conn.execute("UPDATE playlists SET pinned_at = created_at")

    monkeypatch.setattr(db, "SCHEMA_VERSION", next_version)
    monkeypatch.setattr(db, "_migrate", migrate)

    db.init(path)

    conn = _connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == next_version
        assert "pinned_at" in _columns(conn, "playlists")
        # La colonne arrive remplie pour les playlists qui existaient ; celle du Radar, créée
        # après la migration, reste vide.
        rows = {row["id"]: row for row in conn.execute(
            "SELECT id, created_at, pinned_at FROM playlists")}
        assert existing_playlists <= set(rows)
        for playlist_id in existing_playlists:
            assert rows[playlist_id]["pinned_at"] == rows[playlist_id]["created_at"], playlist_id
    finally:
        conn.close()

    after = _contents(path)
    for table, (columns, rows) in before.items():
        seen, seen_rows = after[table]
        assert set(columns) <= set(seen), f"{table} : colonnes perdues"
        projected = sorted(({name: row[name] for name in columns} for row in seen_rows), key=repr)
        for row in rows:
            assert row in projected, f"{table} : ligne perdue {row}"
        # Le Radar et la liste « Importés » s’ajoutent à la première initialisation ; rien d’autre ne bouge.
        expected = len(rows) + 2 if table == "playlists" else len(rows)
        assert len(projected) == expected, f"{table} : {len(projected)} lignes au lieu de {expected}"

    db.init(path)
    assert _contents(path) == after, "une seconde initialisation ne doit rien rejouer"


def _structure(path: Path) -> dict[str, Any]:
    """Ce que le code lit d’une base : colonnes et contraintes, clés étrangères, index, déclencheurs.

    Le texte SQL n’est pas comparé : une colonne ajoutée par ALTER TABLE s’écrit autrement que dans
    une base neuve, sans rien changer à la base. On compare ce que SQLite applique.
    """
    conn = _connect(path)
    try:
        out: dict[str, Any] = {}
        for (name,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"):
            if name.endswith(SHADOW_TABLES):
                continue
            columns = sorted((row[1], (row[2] or "").upper(), row[3], row[4], row[5])
                             for row in conn.execute(f"PRAGMA table_info({name})"))
            keys = sorted((row[2], row[3], row[4], row[5], row[6])
                          for row in conn.execute(f"PRAGMA foreign_key_list({name})"))
            out[f"table {name}"] = (columns, keys)
        for kind in ("index", "trigger"):
            for (name,) in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = ? AND name NOT LIKE 'sqlite_%' "
                    "ORDER BY name", (kind,)):
                if kind == "index":
                    cols = [row[2] for row in conn.execute(f"PRAGMA index_info({name})")]
                    unique = conn.execute(
                        "SELECT \"unique\" FROM pragma_index_list(("
                        "SELECT tbl_name FROM sqlite_master WHERE name = ?)) WHERE name = ?",
                        (name, name)).fetchone()
                    out[f"index {name}"] = (cols, unique[0] if unique else None)
                else:
                    out[f"trigger {name}"] = True
        return out
    finally:
        conn.close()


@pytest.mark.parametrize("version,schema", VERSIONS, ids=[f"v{version}" for version, _ in VERSIONS])
def test_every_migrated_base_ends_like_a_fresh_one(tmp_path: Path, version: int, schema: Path) -> None:
    """Une base ancienne migrée et une base neuve ont la même structure : mêmes colonnes, mêmes
    contraintes, mêmes clés étrangères (dont ce que la suppression d’un titre fait à ses écoutes),
    mêmes index. Sans ce test, une base réelle peut garder une règle que plus aucun test ne voit.
    """
    old = tmp_path / f"v{version}.db"
    _build_version(old, version)
    db.init(old)
    fresh = tmp_path / "neuve.db"
    db.init(fresh)

    migrated, expected = _structure(old), _structure(fresh)
    problems = [f"{key} : absent après migration" for key in expected if key not in migrated]
    problems += [f"{key} : en trop après migration" for key in migrated if key not in expected]
    problems += [f"{key} : {migrated[key]} au lieu de {expected[key]}"
                 for key in expected if key in migrated and migrated[key] != expected[key]]
    assert problems == [], f"v{version} ne rejoint pas une base neuve : " + " ; ".join(problems)
