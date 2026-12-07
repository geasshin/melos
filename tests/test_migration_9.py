"""Migration 9 : la table des playlists à règles part, et le compte se dit par une notice.

La base de départ est fabriquée à la main : le schéma courant, puis la table telle qu’elle était au
schéma 8 (DDL copié de `roadmap/integration:melos/db.py`), des données, et `PRAGMA user_version = 8`.
"""
from __future__ import annotations

from conftest import add_track
from melos import db, notices

# Le DDL exact d’avant la migration 9.
SMART_PLAYLISTS_DDL = """
CREATE TABLE IF NOT EXISTS smart_playlists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    rules       TEXT NOT NULL,
    created_at  TEXT NOT NULL
)
"""

COUNTS = ("tracks", "playlists", "playlist_tracks", "plays")


def _table_exists(conn, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _counts(app) -> dict[str, int]:
    with app.db() as conn:
        return {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in COUNTS}


def _seed_v8(app, tmp_path, smart_playlists: int) -> None:
    """Une bibliothèque au schéma 8 : titres, playlists ordinaires, écoutes, playlists à règles."""
    track_id = add_track(app, tmp_path / "aube.m4a", "Aube", "Les Fixtures", "Premier Disque")
    second_id = add_track(app, tmp_path / "brume.m4a", "Brume", "Les Fixtures", "Premier Disque")
    with app.db() as conn:
        stamp = db.now_iso()
        conn.execute("INSERT INTO playlists (name, kind, created_at, updated_at) "
                     "VALUES ('Ma playlist', 'user', ?, ?)", (stamp, stamp))
        playlist_id = conn.execute("SELECT id FROM playlists WHERE name = 'Ma playlist'").fetchone()[0]
        conn.execute("INSERT INTO playlist_tracks (playlist_id, track_id, position, added_at) "
                     "VALUES (?, ?, 0, ?)", (playlist_id, track_id, stamp))
        conn.execute("INSERT INTO playlist_tracks (playlist_id, track_id, position, added_at) "
                     "VALUES (?, ?, 1, ?)", (playlist_id, second_id, stamp))
        conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, 3.0, 1)",
                     (track_id, stamp))
        conn.execute(SMART_PLAYLISTS_DDL)
        for index in range(smart_playlists):
            conn.execute("INSERT INTO smart_playlists (name, rules, created_at) VALUES (?, ?, ?)",
                         (f"Règles {index + 1}", "{}", stamp))
        conn.execute("PRAGMA user_version = 8")


def test_a_new_database_has_no_smart_playlists_table(tmp_path):
    path = tmp_path / "neuve.db"
    db.init(path)
    with db.connect(path) as conn:
        assert not _table_exists(conn, "smart_playlists")
        # Le schéma 9 a été suivi d’autres : init pose la version courante, jamais 9 en dur.
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert notices.list_notices(conn) == []


def test_migration_9_drops_the_table_and_counts_two_playlists(app, tmp_path):
    _seed_v8(app, tmp_path, smart_playlists=2)
    before = _counts(app)

    db.init(app.config.db_path)

    with app.db() as conn:
        assert not _table_exists(conn, "smart_playlists")
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert notices.list_notices(conn) == [{
            "id": "smart_playlists_removed",
            "message": "Les playlists à règles n’existent plus dans Melos : 2 ont été retirées. "
                       "Tes titres et tes autres playlists ne bougent pas.",
        }]
    assert _counts(app) == before
    assert before["tracks"] == 2 and before["playlist_tracks"] == 2 and before["plays"] == 1


def test_migration_9_says_one_playlist_in_the_singular(app, tmp_path):
    _seed_v8(app, tmp_path, smart_playlists=1)

    db.init(app.config.db_path)

    with app.db() as conn:
        assert not _table_exists(conn, "smart_playlists")
        assert notices.list_notices(conn) == [{
            "id": "smart_playlists_removed",
            "message": "Les playlists à règles n’existent plus dans Melos : 1 a été retirée. "
                       "Tes titres et tes autres playlists ne bougent pas.",
        }]


def test_migration_9_says_nothing_when_there_was_no_smart_playlist(app):
    with app.db() as conn:           # une base neuve relue comme une base du schéma 8
        conn.execute("PRAGMA user_version = 8")

    db.init(app.config.db_path)

    with app.db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert notices.list_notices(conn) == []
