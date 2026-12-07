"""Local full-text search: FTS5 index, accent folding, triggers, /api/tracks?q=."""
from __future__ import annotations

import shutil
import time
from urllib.parse import quote

from conftest import FIXTURES, add_track
from melos import db, library


def _seed(app, tmp_path, specs) -> dict[str, int]:
    """Insert one real file per (title, artist, album) spec; returns {title: id}."""
    ids: dict[str, int] = {}
    for index, (title, artist, album) in enumerate(specs):
        path = tmp_path / f"seed{index}.m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", path)
        ids[title] = add_track(app, path, title, artist, album=album)
    return ids


def _titles(app, query: str, limit: int | None = 20) -> list[str]:
    return [t["title"] for t in library.search_local(app, query, limit)]


def _fts_rows(app) -> list[tuple]:
    with app.db() as conn:
        return [tuple(r) for r in conn.execute(
            "SELECT rowid, title, artist, album FROM tracks_fts ORDER BY rowid")]


# ---------------------------------------------------------------- matching

def test_search_is_accent_and_case_insensitive(app, tmp_path):
    _seed(app, tmp_path, [("Bruxelles", "Angèle", "Brol"), ("Été", "Aya Nakamura", "Nakamura")])

    assert _titles(app, "angele") == ["Bruxelles"]
    assert _titles(app, "ANGÈLE") == ["Bruxelles"]
    assert _titles(app, "bruxelles") == ["Bruxelles"]
    assert _titles(app, "ete") == ["Été"]
    assert _titles(app, "ÉTÉ") == ["Été"]
    # A prefix is enough while typing.
    assert _titles(app, "brux") == ["Bruxelles"]
    # Nothing to do with the library.
    assert _titles(app, "metal") == []


def test_search_matches_artist_and_album_too(app, tmp_path):
    _seed(app, tmp_path, [
        ("Bruxelles", "Angèle", "Brol"),
        ("Djadja", "Aya Nakamura", "Nakamura"),
        ("Paris", "Zola", "Brol"),
    ])

    assert _titles(app, "zola") == ["Paris"]                     # artist
    assert set(_titles(app, "brol")) == {"Bruxelles", "Paris"}   # album
    assert sorted(_titles(app, "nakamura")) == ["Djadja"]


def test_search_ranks_title_before_album_then_by_name(app, tmp_path):
    _seed(app, tmp_path, [
        ("Jour", "Quelqu’un", "Nuit"),     # album hit
        ("Nuit", "Autre", None),           # title hit
        ("Nuit bleue", "Autre", None),     # title hit, longer
    ])

    titles = _titles(app, "nuit")
    assert titles[0] == "Nuit"
    assert set(titles) == {"Nuit", "Nuit bleue", "Jour"}


def test_search_words_are_all_required(app, tmp_path):
    _seed(app, tmp_path, [
        ("Bruxelles", "Angèle", "Brol"),
        ("Bruxelles je t’aime", "Angèle", "Nonante-Cinq"),
        ("Djadja", "Aya Nakamura", "Nakamura"),
    ])

    assert sorted(_titles(app, "angele bruxelles")) == ["Bruxelles", "Bruxelles je t’aime"]
    assert _titles(app, "angele djadja") == []


def test_empty_library_and_empty_query_return_an_empty_list(app):
    assert library.search_local(app, "angele", 20) == []
    assert library.search_local(app, "", 20) == []
    assert library.search_local(app, None, 20) == []
    assert library.search_local(app, "   ", 20) == []
    assert library.search_local(app, "++", 20) == []   # no letter, no digit


# ---------------------------------------------------------------- the index

def test_title_change_and_delete_leave_the_index(app, tmp_path):
    ids = _seed(app, tmp_path, [("Bruxelles", "Angèle", "Brol")])
    assert _titles(app, "bruxelles") == ["Bruxelles"]

    with app.db() as conn:
        conn.execute("UPDATE tracks SET title = ? WHERE id = ?", ("Atomium", ids["Bruxelles"]))
    assert _titles(app, "bruxelles") == []
    assert _titles(app, "atomium") == ["Atomium"]

    with app.db() as conn:
        conn.execute("DELETE FROM tracks WHERE id = ?", (ids["Bruxelles"],))
    assert _titles(app, "atomium") == []
    assert _fts_rows(app) == []


def test_artist_and_album_renames_reach_the_index(app, tmp_path):
    _seed(app, tmp_path, [("Bruxelles", "Angèle", "Brol")])

    with app.db() as conn:
        conn.execute("UPDATE artists SET name = ? WHERE name = ?", ("Van Laeken", "Angèle"))
    assert _titles(app, "angele") == []
    assert _titles(app, "laeken") == ["Bruxelles"]

    with app.db() as conn:
        conn.execute("UPDATE albums SET title = ? WHERE title = ?", ("Brol Deluxe", "Brol"))
    assert _titles(app, "brol deluxe") == ["Bruxelles"]
    assert _titles(app, "brol") == ["Bruxelles"]   # the token is still there


def test_album_deletion_clears_the_album_column(app, tmp_path):
    ids = _seed(app, tmp_path, [("Bruxelles", "Angèle", "Brol")])

    with app.db() as conn:
        album_id = conn.execute("SELECT album_id FROM tracks WHERE id = ?", (ids["Bruxelles"],)).fetchone()[0]
        conn.execute("DELETE FROM albums WHERE id = ?", (album_id,))
    assert _titles(app, "brol") == []
    assert _titles(app, "bruxelles") == ["Bruxelles"]


def test_index_is_rebuilt_for_rows_written_before_it_existed(app, tmp_path):
    _seed(app, tmp_path, [("Bruxelles", "Angèle", "Brol"), ("Djadja", "Aya Nakamura", "Nakamura")])
    assert len(_fts_rows(app)) == 2

    with app.db() as conn:           # index emptied behind its back
        conn.execute("DELETE FROM tracks_fts")
    assert _fts_rows(app) == []

    db.init(app.config.db_path)
    assert len(_fts_rows(app)) == 2
    assert _titles(app, "angele") == ["Bruxelles"]

    db.init(app.config.db_path)      # idempotent: no duplicate rows
    assert len(_fts_rows(app)) == 2


def test_a_database_from_the_previous_schema_gets_its_index(app, tmp_path):
    _seed(app, tmp_path, [("Bruxelles", "Angèle", "Brol"), ("Djadja", "Aya Nakamura", "Nakamura")])
    assert _titles(app, "angele") == ["Bruxelles"]

    with app.db() as conn:           # what a 0.1.x library looks like: no index, no triggers
        for trigger in ("tracks_fts_insert", "tracks_fts_update", "tracks_fts_delete",
                        "tracks_fts_artist", "tracks_fts_album"):
            conn.execute(f"DROP TRIGGER {trigger}")
        conn.execute("DROP TABLE tracks_fts")
        conn.execute("PRAGMA user_version = 2")

    db.init(app.config.db_path)

    with app.db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert len(_fts_rows(app)) == 2
    assert _titles(app, "angele") == ["Bruxelles"]
    assert _titles(app, "nakamura") == ["Djadja"]


# ---------------------------------------------------------------- the route

def test_api_tracks_search_keeps_its_shape_and_pages(app, client, tmp_path):
    _seed(app, tmp_path, [
        ("Bruxelles", "Angèle", "Brol"),
        ("Bruxelles je t’aime", "Angèle", "Nonante-Cinq"),
        ("Djadja", "Aya Nakamura", "Nakamura"),
    ])

    status, body = client.get("/api/tracks?q=angele")
    assert status == 200
    assert set(body) == {"items", "total"}
    assert body["total"] == 2
    assert [t["title"] for t in body["items"]] == ["Bruxelles", "Bruxelles je t’aime"]
    first = body["items"][0]
    assert first["artist"] == "Angèle" and first["album"] == "Brol"
    assert first["stream"] == f"/api/stream/{first['id']}"
    assert "path" not in first and "deletable" in first

    status, body = client.get("/api/tracks?q=angele&limit=1&offset=1")
    assert status == 200 and body["total"] == 2
    assert [t["title"] for t in body["items"]] == ["Bruxelles je t’aime"]

    # Accented query, encoded as the client would send it.
    status, body = client.get("/api/tracks?q=" + quote("Angèle"))
    assert status == 200 and body["total"] == 2

    status, body = client.get("/api/tracks?q=zzzz")
    assert status == 200 and body == {"items": [], "total": 0}


def test_api_tracks_search_is_on_the_empty_library(client):
    status, body = client.get("/api/tracks?q=angele")
    assert status == 200 and body == {"items": [], "total": 0}


def test_api_tracks_search_survives_fts_syntax(app, client, tmp_path):
    _seed(app, tmp_path, [("Bruxelles", "Angèle", "Brol")])

    for raw in ('"bruxelles', "bruxelles*", "OR", "NEAR(brux,elles)", "-bruxelles",
                "%bruxelles%", "bruxelles OR djadja", "a:b"):
        status, body = client.get("/api/tracks?q=" + quote(raw))
        assert status == 200, raw
        assert set(body) == {"items", "total"}, raw

    # A one-word operator stays a word, not an FTS5 operator.
    status, body = client.get("/api/tracks?q=" + quote("OR"))
    assert status == 200 and body["total"] == 0


def test_api_tracks_one_character_uses_the_old_like_path(app, client, tmp_path, monkeypatch):
    _seed(app, tmp_path, [("Bruxelles", "Angèle", "Brol"), ("Djadja", "Aya Nakamura", "Nakamura")])
    calls: list[str] = []
    real = library.search_local

    def spy(app_, query, limit=50, offset=0, artist_id=None):
        calls.append(query)
        return real(app_, query, limit=limit, offset=offset, artist_id=artist_id)

    monkeypatch.setattr(library, "search_local", spy)

    status, body = client.get("/api/tracks?q=b")
    assert status == 200, body
    assert body["total"] == 1 and body["items"][0]["title"] == "Bruxelles"
    assert calls == []

    status, body = client.get("/api/tracks?q=br")
    assert status == 200 and body["total"] == 1
    assert calls == ["br"]


# ---------------------------------------------------------------- scale

def test_search_holds_on_a_library_of_several_thousand_tracks(app):
    stamp = "2026-01-01T00:00:00Z"
    with app.db() as conn:
        artist_id = conn.execute(
            "INSERT INTO artists (name, name_key, created_at) VALUES ('Massif', 'massif', ?)",
            (stamp,)).lastrowid
        conn.executemany(
            "INSERT INTO tracks (title, artist_id, path, source, liked, added_at) "
            "VALUES (?, ?, ?, 'import', 1, ?)",
            [(f"Titre {index:04d}", artist_id, f"/tmp/melos-scale-{index}.m4a", stamp)
             for index in range(4000)])
        bruxelles = conn.execute(
            "INSERT INTO tracks (title, artist_id, path, source, liked, added_at) "
            "VALUES ('Bruxelles', ?, '/tmp/melos-scale-bruxelles.m4a', 'import', 1, ?)",
            (artist_id, stamp)).lastrowid
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracks_fts").fetchone()[0] == 4001

    started = time.perf_counter()
    found = library.search_local(app, "bruxelles", 20)
    elapsed = time.perf_counter() - started

    assert [t["id"] for t in found] == [bruxelles]
    # Measured in milliseconds; two seconds only fails a pathological regression.
    assert elapsed < 2.0, elapsed
