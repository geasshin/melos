"""Metadata edit: only the SQLite row changes, the imported file is never touched."""
from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

import pytest

from conftest import FIXTURES, add_track
from melos import models

# The Track shape frozen by docs/contrat.md; the PATCH response must be exactly this.
TRACK_KEYS = {
    "id", "title", "artist", "artist_id", "artist_credit", "album", "album_id", "track_no",
    "disc_no", "year", "duration", "cover", "liked", "muted", "removed_at", "source", "yt_id",
    "play_count", "added_at", "last_played_at", "stream", "deletable", "gain",
}


def _track(app, folder: Path, name: str = "01 Aube.m4a", title: str = "Aube",
           artist: str = "Les Fixtures", album: str | None = "Premier Disque", **extra) -> tuple[int, Path]:
    """A real audio file plus its row, without going through the import machinery."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    shutil.copy(FIXTURES / "tone-a.m4a", path)
    return add_track(app, path, title, artist, album, **extra), path


def _snapshot(folder: Path) -> dict[str, tuple[int, int]]:
    return {p.name: (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(folder.iterdir()) if p.is_file()}


def _stored(app, track_id: int) -> dict:
    with app.db() as conn:
        return dict(conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone())


# ---------------------------------------------------------------- the file never moves

def test_editing_the_title_keeps_the_same_file_path(app, client, tmp_path):
    track_id, path = _track(app, tmp_path / "originaux")
    before = _snapshot(path.parent)

    status, body = client.patch(f"/api/tracks/{track_id}", {"title": "Aube II"})

    assert status == 200
    assert body["track"]["title"] == "Aube II"
    row = _stored(app, track_id)
    assert row["path"] == str(path)
    assert row["source"] == "import" and row["managed"] == 0
    assert path.exists()
    assert path.read_bytes() == (FIXTURES / "tone-a.m4a").read_bytes()
    assert _snapshot(path.parent) == before
    assert not list(path.parent.glob("*Aube II*"))


def test_edit_never_renames_nor_moves_a_file(app, client, tmp_path, monkeypatch):
    track_id, path = _track(app, tmp_path / "originaux")

    def forbidden(*_args, **_kwargs):
        raise AssertionError("un fichier importé ne se renomme jamais")

    monkeypatch.setattr(os, "rename", forbidden)
    monkeypatch.setattr(os, "replace", forbidden)
    monkeypatch.setattr(shutil, "move", forbidden)

    status, body = client.patch(f"/api/tracks/{track_id}", {
        "title": "Aube II", "artist": "Autre Groupe", "album": "Second Disque", "year": 2001,
    })

    assert status == 200
    assert body["track"]["title"] == "Aube II"
    assert path.exists() and _stored(app, track_id)["path"] == str(path)


# ---------------------------------------------------------------- artists and albums

def test_artist_edit_creates_the_artist_and_its_sort_key(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux")

    status, body = client.patch(f"/api/tracks/{track_id}", {"artist": "Autre Groupe"})

    assert status == 200
    track = body["track"]
    assert track["artist"] == "Autre Groupe"
    assert track["artist_credit"] == "Autre Groupe"
    with app.db() as conn:
        artist = conn.execute("SELECT id, name, name_key FROM artists WHERE name = ?",
                              ("Autre Groupe",)).fetchone()
        stored = conn.execute("SELECT artist_id, artist_credit FROM tracks WHERE id = ?",
                              (track_id,)).fetchone()
    assert artist is not None
    assert artist["name_key"] == "autre groupe" == models.name_key("Autre Groupe")
    assert stored["artist_id"] == artist["id"]
    assert stored["artist_credit"] == "Autre Groupe"


def test_existing_artist_is_reused_not_duplicated(app, client, tmp_path):
    folder = tmp_path / "originaux"
    first, _ = _track(app, folder, name="a.m4a", title="Aube", artist="Les Fixtures")
    second, _ = _track(app, folder, name="b.m4a", title="Brume", artist="Autre Groupe")

    status, _ = client.patch(f"/api/tracks/{first}", {"artist": "Autre Groupe"})

    assert status == 200
    with app.db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM artists WHERE name_key = ?",
                             ("autre groupe",)).fetchone()[0]
        moved = conn.execute("SELECT artist_id FROM tracks WHERE id = ?", (first,)).fetchone()[0]
        other = conn.execute("SELECT artist_id FROM tracks WHERE id = ?", (second,)).fetchone()[0]
    assert count == 1
    assert moved == other


def test_album_edit_creates_the_album(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux", year=1999)

    status, body = client.patch(f"/api/tracks/{track_id}", {
        "album": "Second Disque", "year": 2001, "track_no": 2, "disc_no": 1,
    })

    assert status == 200
    track = body["track"]
    assert track["album"] == "Second Disque"
    assert track["year"] == 2001
    assert track["track_no"] == 2 and track["disc_no"] == 1
    with app.db() as conn:
        album = conn.execute("SELECT id, title, title_key, artist_id, year FROM albums WHERE title = ?",
                             ("Second Disque",)).fetchone()
    assert album is not None
    assert album["title_key"] == "second disque"
    assert album["year"] == 2001
    assert album["artist_id"] == track["artist_id"]
    assert track["album_id"] == album["id"]


def test_moving_the_only_track_prunes_the_old_album(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux")

    status, _ = client.patch(f"/api/tracks/{track_id}", {"album": "Second Disque"})

    assert status == 200
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM albums WHERE title = ?",
                            ("Premier Disque",)).fetchone()[0] == 0


def test_clearing_album_and_numbers(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux", track_no=3, disc_no=1, year=1999)

    status, body = client.patch(f"/api/tracks/{track_id}", {
        "album": None, "track_no": None, "disc_no": "", "year": "",
    })

    assert status == 200
    track = body["track"]
    assert track["album"] is None and track["album_id"] is None
    assert track["track_no"] is None
    assert track["disc_no"] is None
    assert track["year"] is None


def test_only_the_sent_fields_change(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux", track_no=1, disc_no=1, year=1999)
    before = _stored(app, track_id)

    status, body = client.patch(f"/api/tracks/{track_id}", {"artist": "Autre Groupe"})

    assert status == 200
    track = body["track"]
    assert track["title"] == "Aube"
    assert track["album"] == "Premier Disque" and track["album_id"] == before["album_id"]
    assert track["track_no"] == 1 and track["disc_no"] == 1 and track["year"] == 1999
    after = _stored(app, track_id)
    for untouched in ("duration", "liked", "play_count", "added_at", "path", "source", "managed"):
        assert after[untouched] == before[untouched]


# ---------------------------------------------------------------- validation

def test_unknown_field_is_refused(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux")

    status, body = client.patch(f"/api/tracks/{track_id}", {"bpm": 120})
    assert status == 422
    assert body["error"]["code"] == "unknown_field"
    assert "bpm" in body["error"]["message"]

    status, body = client.patch(f"/api/tracks/{track_id}", {"title": "Autre", "path": "/tmp/x.m4a"})
    assert status == 422
    assert body["error"]["code"] == "unknown_field"
    assert _stored(app, track_id)["title"] == "Aube"


@pytest.mark.parametrize("title", ["", "   ", 12, None, ["Aube"]])
def test_empty_or_non_text_title_is_refused(app, client, tmp_path, title):
    track_id, _ = _track(app, tmp_path / "originaux")

    status, body = client.patch(f"/api/tracks/{track_id}", {"title": title})

    assert status == 422
    assert body["error"]["code"] == "title_invalid"
    assert _stored(app, track_id)["title"] == "Aube"


@pytest.mark.parametrize("year", ["mille", "19x8", "1998.0", 1998.5, True, -1, 100000])
def test_non_numeric_year_is_refused(app, client, tmp_path, year):
    track_id, _ = _track(app, tmp_path / "originaux")

    status, body = client.patch(f"/api/tracks/{track_id}", {"year": year})

    assert status == 422
    assert body["error"]["code"] == "year_invalid"


def test_numeric_strings_are_accepted(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux")

    status, body = client.patch(f"/api/tracks/{track_id}", {
        "year": "1998", "track_no": "7", "disc_no": "2",
    })

    assert status == 200
    track = body["track"]
    assert track["year"] == 1998
    assert track["track_no"] == 7 and track["disc_no"] == 2


def test_empty_edit_is_refused(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux")

    status, body = client.patch(f"/api/tracks/{track_id}", {})

    assert status == 422
    assert body["error"]["code"] == "no_fields"


def test_unknown_track_is_not_found(client):
    status, body = client.patch("/api/tracks/9999", {"title": "Aube II"})

    assert status == 404
    assert body["error"]["code"] == "track_not_found"


# ---------------------------------------------------------------- shape and journal

def test_patch_returns_exactly_the_track_shape(app, client, tmp_path):
    track_id, _ = _track(app, tmp_path / "originaux")

    status, body = client.patch(f"/api/tracks/{track_id}", {"title": "Aube II"})

    assert status == 200
    assert set(body["track"]) == TRACK_KEYS
    assert body["track"]["stream"] == f"/api/stream/{track_id}"
    read_status, read_body = client.get(f"/api/tracks/{track_id}")
    assert read_status == 200
    assert body["track"] == read_body["track"]


def test_the_response_lists_the_fields_corrected_by_hand(app, client, tmp_path):
    """`edited` dit à l’interface ce qu’un réimport ne remplacera plus (V7)."""
    track_id, _ = _track(app, tmp_path / "originaux")

    status, body = client.patch(f"/api/tracks/{track_id}", {"title": "Aube II"})
    assert status == 200 and body["edited"] == ["title"]

    status, body = client.patch(f"/api/tracks/{track_id}",
                                {"year": 2001, "title": "Aube II"})
    assert status == 200 and body["edited"] == ["title", "year"]

    # Un champ envoyé avec la valeur déjà en base n'est pas une correction : il ne s'ajoute pas.
    status, body = client.patch(f"/api/tracks/{track_id}", {"title": "Aube II", "artist": "Les Fixtures"})
    assert status == 200 and body["edited"] == ["title", "year"]

    with app.db() as conn:
        stored = conn.execute("SELECT edited FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]
    assert stored == '["title", "year"]'


def test_change_is_journalled(app, client, tmp_path, caplog):
    track_id, _ = _track(app, tmp_path / "originaux")

    with caplog.at_level(logging.INFO, logger="melos.edit"):
        status, _ = client.patch(f"/api/tracks/{track_id}", {
            "title": "Aube II", "artist": "Autre Groupe",
        })

    assert status == 200
    lines = [record.getMessage() for record in caplog.records if record.name == "melos.edit"]
    assert len(lines) == 1
    assert "titre" in lines[0] and "Aube II" in lines[0]
    assert "artiste" in lines[0] and "Autre Groupe" in lines[0]
    assert "marqués : titre, artiste" in lines[0]
