"""Recherche par paroles : index plein texte (schéma 12), ligne rendue, balayage poli."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from conftest import add_track
from melos import db, lyrics, scheduler

SCHEMAS = Path(__file__).resolve().parent / "fixtures" / "schemas"


class FakeClient:
    """Stands in for LrclibClient: counts calls and replays canned rows."""

    def __init__(self, rows=()):
        self.rows = list(rows)
        self.calls: list[tuple[str, dict]] = []

    def get_json(self, path: str, params: dict | None = None):
        self.calls.append((path, dict(params or {})))
        return 200, self.rows


def lrclib_row(title: str = "Aube", artist: str = "Les Fixtures", duration: int = 214,
               synced: str | None = "[00:12.50]Première ligne\n[00:17.00]Deuxième ligne",
               plain: str | None = None) -> dict:
    return {
        "id": 11, "trackName": title, "artistName": artist, "albumName": "Premier Disque",
        "duration": duration, "instrumental": False, "plainLyrics": plain, "syncedLyrics": synced,
    }


def add_liked(app, tmp_path, title: str = "Aube", liked: bool = True) -> int:
    track_id = add_track(app, tmp_path / f"{title}.m4a", title, "Les Fixtures", "Premier Disque",
                         duration=214.0)
    if not liked:
        with app.db() as conn:
            conn.execute("UPDATE tracks SET liked = 0 WHERE id = ?", (track_id,))
    return track_id


def fetch(app, track_id: int, title: str = "Aube", client=None):
    return lyrics.fetch(app, {"id": track_id, "title": title, "artist": "Les Fixtures",
                              "album": "Premier Disque", "duration": 214.0},
                        client=client or FakeClient([lrclib_row(title)]))


# ---------------------------------------------------------------- indexing

def test_found_lyrics_are_indexed_and_found_without_accents(app, tmp_path):
    track_id = add_liked(app, tmp_path)
    entry = fetch(app, track_id)
    assert entry["status"] == "found"

    with app.db() as conn:
        row = conn.execute("SELECT text FROM lyrics_fts WHERE track_id = ?", (track_id,)).fetchone()
    assert row is not None and "Première ligne" in row[0]

    results = lyrics.search(app, "premiere")
    assert [item["track"]["id"] for item in results] == [track_id]
    assert results[0]["line"] == "Première ligne"
    assert results[0]["track"]["stream"] == f"/api/stream/{track_id}"


def test_search_returns_the_line_holding_every_word(app, tmp_path):
    track_id = add_liked(app, tmp_path)
    fetch(app, track_id)

    assert lyrics.search(app, "deuxieme ligne")[0]["line"] == "Deuxième ligne"
    assert lyrics.search(app, "PREMIÈRE LIGNE")[0]["line"] == "Première ligne"
    # Aucune ligne ne porte les deux mots : on rend la première qui en porte un.
    assert lyrics.search(app, "premiere deuxieme")[0]["line"] == "Première ligne"


def test_search_only_returns_liked_tracks(app, tmp_path):
    liked = add_liked(app, tmp_path, "Aube")
    other = add_liked(app, tmp_path, "Brume", liked=False)
    fetch(app, liked)
    fetch(app, other, "Brume")

    results = lyrics.search(app, "premiere")
    assert [item["track"]["id"] for item in results] == [liked]
    assert other not in [item["track"]["id"] for item in results]


def test_deleting_a_track_removes_its_index_row(app, tmp_path):
    track_id = add_liked(app, tmp_path)
    fetch(app, track_id)
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM lyrics_fts WHERE track_id = ?",
                            (track_id,)).fetchone()[0] == 1
        conn.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM lyrics_fts WHERE track_id = ?",
                            (track_id,)).fetchone()[0] == 0


def test_plain_lyrics_are_indexed_when_nothing_is_synced(app, tmp_path):
    track_id = add_liked(app, tmp_path)
    row = lrclib_row(synced=None, plain="Première ligne\nDeuxième ligne")
    assert fetch(app, track_id, client=FakeClient([row]))["status"] == "found"
    assert lyrics.search(app, "deuxieme")[0]["line"] == "Deuxième ligne"


# ---------------------------------------------------------------- schema 12

def test_schema_12_adds_the_lyrics_index_to_an_old_database(tmp_path):
    path = tmp_path / "v8.db"
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript((SCHEMAS / "v8.sql").read_text(encoding="utf-8"))
        conn.execute("PRAGMA user_version = 8")
        conn.commit()
    finally:
        conn.close()

    db.init(path)

    with db.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert db.SCHEMA_VERSION >= 12
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        triggers = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
        assert "lyrics_fts" in tables
        assert "lyrics_fts_delete" in triggers
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'lyrics_fts'").fetchone()[0]
        assert "unicode61 remove_diacritics 2" in sql


# ---------------------------------------------------------------- backfill and sweep

def test_backfill_indexes_cache_files_written_before_schema_12(app, tmp_path):
    track_id = add_liked(app, tmp_path)
    path = lyrics.cache_path(app, track_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "version": lyrics.CACHE_VERSION, "track_id": track_id, "status": "found",
        "instrumental": False, "source": {}, "plain": None,
        "synced": [{"time": 1.0, "text": "Ligne ancienne"}],
    }), encoding="utf-8")

    assert lyrics.search(app, "ancienne") == []
    assert lyrics.backfill_index(app) == {"indexed": 1, "cursor": "", "done": True}
    assert lyrics.search(app, "ancienne")[0]["track"]["id"] == track_id


def test_backfill_resumes_with_its_cursor(app, tmp_path):
    first = add_liked(app, tmp_path, "Aube")
    second = add_liked(app, tmp_path, "Brume")
    for track_id, line in ((first, "Ligne ancienne"), (second, "Autre souvenir")):
        path = lyrics.cache_path(app, track_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "version": lyrics.CACHE_VERSION, "track_id": track_id, "status": "found",
            "instrumental": False, "source": {}, "plain": None,
            "synced": [{"time": 1.0, "text": line}],
        }), encoding="utf-8")

    step = lyrics.backfill_index(app, limit=1)
    assert step["indexed"] == 1 and step["done"] is False and step["cursor"]
    last = lyrics.backfill_index(app, limit=1, after=step["cursor"])
    assert last["done"] is True
    assert lyrics.search(app, "souvenir")[0]["track"]["id"] == second
    assert lyrics.search(app, "ancienne")[0]["track"]["id"] == first


def test_sweep_fetches_one_liked_track_per_wake_up(app, tmp_path):
    first = add_liked(app, tmp_path, "Aube")
    second = add_liked(app, tmp_path, "Brume")
    app.config.network = True
    client = FakeClient([lrclib_row()])

    result = lyrics.sweep(app, client=client)
    assert result["fetched"] == 1
    assert len(client.calls) == 1

    again = lyrics.sweep(app, after_id=result["cursor"], client=client)
    assert again["fetched"] == 1
    assert len(client.calls) == 2
    assert lyrics.search(app, "premiere"), "les paroles récupérées sont indexées"
    assert first and second


def test_sweep_does_nothing_when_the_network_is_off(app, tmp_path):
    add_liked(app, tmp_path)
    app.config.network = False
    client = FakeClient([lrclib_row()])
    assert lyrics.sweep(app, client=client) == {"fetched": 0, "cursor": 0}
    assert client.calls == []


def test_sweep_only_fetches_liked_tracks(app, tmp_path):
    add_liked(app, tmp_path, "Aube", liked=False)
    app.config.network = True
    client = FakeClient([lrclib_row()])
    assert lyrics.sweep(app, client=client)["fetched"] == 0
    assert client.calls == []


def test_scheduler_indexes_the_existing_cache_once(app, tmp_path):
    track_id = add_liked(app, tmp_path)
    path = lyrics.cache_path(app, track_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "version": lyrics.CACHE_VERSION, "track_id": track_id, "status": "found",
        "instrumental": False, "source": {}, "plain": None,
        "synced": [{"time": 1.0, "text": "Ligne ancienne"}],
    }), encoding="utf-8")
    task = scheduler.Scheduler(app, first_delay=0)

    task._lyrics()
    assert lyrics.search(app, "ancienne")
    assert task._get(scheduler.LYRICS_INDEX_SETTING)
    assert task._get(scheduler.LYRICS_SWEEP_SETTING) is None  # réseau coupé : aucun balayage


# ---------------------------------------------------------------- route

def test_search_route_answers_short_queries_with_an_empty_list(app, client, tmp_path):
    track_id = add_liked(app, tmp_path)
    fetch(app, track_id)

    status, body = client.get("/api/search/lyrics?q=pr")
    assert status == 200 and body == {"items": []}
    status, body = client.get("/api/search/lyrics")
    assert status == 200 and body == {"items": []}
    status, body = client.get("/api/search/lyrics?q=premiere")
    assert status == 200
    assert body["items"][0]["track"]["id"] == track_id
    assert body["items"][0]["line"] == "Première ligne"
    assert set(body["items"][0]) == {"track", "line", "parts"}
    assert body["items"][0]["parts"] == [{"text": "Première", "match": True},
                                         {"text": " ligne", "match": False}]


# ---------------------------------------------------------------- highlight

def test_parts_set_the_searched_words_apart_accents_and_case_ignored():
    parts = lyrics._line_parts("Je T’AIME, à la folie", lyrics._terms("t'aime a la"))
    assert "".join(part["text"] for part in parts) == "Je T’AIME, à la folie"
    # Les mots voisins trouvés font un seul surlignage, séparateurs compris.
    assert parts == [{"text": "Je ", "match": False},
                     {"text": "T’AIME, à la", "match": True},
                     {"text": " folie", "match": False}]


def test_parts_mark_every_place_and_never_a_fragment_of_a_word():
    parts = lyrics._line_parts("La nuit, la nuitée, la nuit", lyrics._terms("nuit"))
    assert [part["text"] for part in parts if part["match"]] == ["nuit", "nuit"]
    assert "".join(part["text"] for part in parts) == "La nuit, la nuitée, la nuit"


def test_parts_of_a_line_without_the_words_is_the_line_alone():
    assert lyrics._line_parts("Première ligne", ["absent"]) == [{"text": "Première ligne", "match": False}]
    assert lyrics._line_parts("", ["absent"]) == []


def test_parts_survive_characters_outside_the_basic_plane(app, tmp_path):
    track_id = add_liked(app, tmp_path)
    fetch(app, track_id, client=FakeClient([lrclib_row(synced="[00:01.00]🔥 Le feu brûle 🔥 encore")]))
    item = lyrics.search(app, "brule encore")[0]
    assert item["line"] == "🔥 Le feu brûle 🔥 encore"
    assert [part["text"] for part in item["parts"] if part["match"]] == ["brûle 🔥 encore"]


def test_a_query_under_three_characters_finds_nothing_even_when_a_word_matches(app, client, tmp_path):
    track_id = add_liked(app, tmp_path)
    fetch(app, track_id, client=FakeClient([lrclib_row(synced="[00:01.00]On y va\n[00:03.00]Encore")]))

    # « on » est un mot des paroles : sans le seuil, il rendrait le titre à chaque frappe.
    status, body = client.get("/api/search/lyrics?q=on")
    assert status == 200 and body == {"items": []}
    status, body = client.get("/api/search/lyrics?q=on%20y")
    assert [item["track"]["id"] for item in body["items"]] == [track_id]
