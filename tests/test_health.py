"""Library health: missing files, orphan files, selective forget. No file is ever deleted."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from conftest import FIXTURES, add_track
from melos import health


def _copy(directory: Path, name: str, source: str = "tone-a.m4a") -> Path:
    target = directory / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / source, target)
    return target


def _track_ids(app) -> set[int]:
    with app.db() as conn:
        return {int(r[0]) for r in conn.execute("SELECT id FROM tracks").fetchall()}


# ---------------------------------------------------------------- missing

def test_missing_files_reports_a_deleted_file_with_its_metadata(app):
    music = app.music_dir()
    gone = _copy(music, "Disparu.m4a")
    kept = _copy(music, "Garde.m4a")
    gone_id = add_track(app, gone, "Disparu", "Les Fixtures", "Premier Disque")
    kept_id = add_track(app, kept, "Garde", "Les Fixtures", "Premier Disque")
    expected_size = gone.stat().st_size
    gone.unlink()

    missing = health.missing_files(app)

    assert [m["id"] for m in missing] == [gone_id]
    item = missing[0]
    assert item == {
        "id": gone_id,
        "title": "Disparu",
        "artist": "Les Fixtures",
        "album": "Premier Disque",
        "path": str(gone),
        "added_at": item["added_at"],
        "size": expected_size,
    }
    assert item["added_at"]
    assert kept_id not in {m["id"] for m in missing}
    assert kept.exists()


def test_missing_files_limit(app):
    music = app.music_dir()
    ids = []
    for name in ("Un.m4a", "Deux.m4a", "Trois.m4a"):
        path = _copy(music, name)
        ids.append(add_track(app, path, name, "Artiste"))
        path.unlink()

    assert len(health.missing_files(app)) == 3
    assert len(health.missing_files(app, limit=2)) == 2
    assert health.missing_files(app, limit=0) == []


def test_missing_files_ignores_a_directory_at_the_track_path(app):
    music = app.music_dir()
    path = music / "Dossier.m4a"
    path.mkdir()
    track_id = add_track(app, path, "Dossier", "Artiste")

    assert [m["id"] for m in health.missing_files(app)] == [track_id]


# ---------------------------------------------------------------- orphans

def test_orphan_files_lists_only_playable_files_without_a_row(app):
    music = app.music_dir()
    known = _copy(music, "Connu.m4a")
    add_track(app, known, "Connu", "Les Fixtures")
    orphan = _copy(music / "Sous-dossier", "Inconnu.mp3", "tone-b.mp3")
    _copy(music, "Illisible.opus", "tone-d.opus")
    _copy(music, ".cache.m4a")

    orphans = health.orphan_files(app, music)

    assert [o["path"] for o in orphans] == [str(orphan)]
    assert orphans[0]["name"] == "Inconnu.mp3"
    assert orphans[0]["size"] == orphan.stat().st_size
    assert orphans[0]["mtime"] == orphan.stat().st_mtime


def test_orphan_files_accepts_a_missing_root(app, tmp_path):
    assert health.orphan_files(app, tmp_path / "absent") == []


def test_orphan_files_does_not_flag_a_path_stored_through_a_symlink(app, tmp_path):
    real = tmp_path / "real-music"
    real.mkdir()
    link = tmp_path / "linked-music"
    link.symlink_to(real, target_is_directory=True)
    path = _copy(real, "Lien.m4a")
    add_track(app, path, "Lien", "Artiste")

    assert health.orphan_files(app, link) == []


# ---------------------------------------------------------------- report

def test_report_on_a_healthy_library_returns_two_empty_lists(app):
    assert health.report(app) == {"missing": [], "orphans": [], "counts": {"missing": 0, "orphans": 0}}


def test_report_counts_both_lists(app):
    music = app.music_dir()
    gone = _copy(music, "Parti.m4a")
    add_track(app, gone, "Parti", "Artiste")
    gone.unlink()
    _copy(music, "Sans ligne.m4a")

    state = health.report(app)
    assert [m["title"] for m in state["missing"]] == ["Parti"]
    assert [o["name"] for o in state["orphans"]] == ["Sans ligne.m4a"]
    assert state["counts"] == {"missing": 1, "orphans": 1}


# ---------------------------------------------------------------- forget

def test_forget_removes_only_the_requested_missing_tracks(app):
    music = app.music_dir()
    first = _copy(music, "Un.m4a")
    second = _copy(music, "Deux.m4a")
    kept = _copy(music, "Trois.m4a")
    first_id = add_track(app, first, "Un", "Artiste")
    second_id = add_track(app, second, "Deux", "Artiste")
    kept_id = add_track(app, kept, "Trois", "Artiste")
    first.unlink()
    second.unlink()

    result = health.forget_missing(app, [first_id, 999_999])

    assert result["forgotten"] == [first_id]
    assert result["ignored"] == [999_999]
    assert result["counts"] == {"forgotten": 1, "ignored": 1}
    assert _track_ids(app) == {second_id, kept_id}
    assert kept.exists() and not second.exists()


def test_forget_ignores_an_unknown_id_without_error(app):
    assert health.forget_missing(app, [404])["forgotten"] == []
    assert health.forget_missing(app, [])["counts"] == {"forgotten": 0, "ignored": 0}


def test_forget_keeps_a_track_whose_file_still_exists(app):
    music = app.music_dir()
    path = _copy(music, "Present.m4a", "tone-c.flac")
    track_id = add_track(app, path, "Present", "Artiste")

    result = health.forget_missing(app, [track_id])

    assert result["forgotten"] == [] and result["ignored"] == [track_id]
    assert _track_ids(app) == {track_id}
    assert path.exists()


def test_forget_never_deletes_a_file_even_when_it_is_managed(app):
    music = app.music_dir()
    path = _copy(music, "Gere.m4a")
    track_id = add_track(app, path, "Gere", "Artiste", managed=1)

    health.forget_missing(app, [track_id])

    assert path.exists()
    assert _track_ids(app) == {track_id}


def test_forget_cleans_up_albums_and_artists_left_empty(app):
    music = app.music_dir()
    path = _copy(music, "Seul.m4a")
    track_id = add_track(app, path, "Seul", "Artiste Solitaire", "Album Solitaire")
    path.unlink()

    health.forget_missing(app, [track_id])

    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM albums").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM artists").fetchone()[0] == 0


def test_forget_ignores_duplicate_and_malformed_ids(app):
    music = app.music_dir()
    path = _copy(music, "Un.m4a")
    track_id = add_track(app, path, "Un", "Artiste")
    path.unlink()

    result = health.forget_missing(app, [track_id, track_id, "abc", None, True])

    assert result["forgotten"] == [track_id]
    assert _track_ids(app) == set()


# ---------------------------------------------------------------- routes

def test_route_get_health_files(client):
    status, body = client.get("/api/health/files")
    assert status == 200
    assert body == {"missing": [], "orphans": [], "counts": {"missing": 0, "orphans": 0}}


def test_route_get_health_files_after_a_file_vanishes(client, app):
    music = app.music_dir()
    path = _copy(music, "Parti.m4a")
    track_id = add_track(app, path, "Parti", "Artiste")
    path.unlink()

    status, body = client.get("/api/health/files")

    assert status == 200
    assert [m["id"] for m in body["missing"]] == [track_id]
    assert body["orphans"] == []
    assert body["counts"] == {"missing": 1, "orphans": 0}


def test_route_forget_track(client, app):
    music = app.music_dir()
    path = _copy(music, "Parti.m4a")
    track_id = add_track(app, path, "Parti", "Artiste")
    path.unlink()

    status, body = client.post("/api/health/files/forget", {"track_ids": [track_id]})

    assert status == 200
    assert body["forgotten"] == [track_id]
    assert _track_ids(app) == set()


def test_route_forget_rejects_a_bad_track_ids(client):
    status, body = client.post("/api/health/files/forget", {"track_ids": "1,2"})
    assert status == 422
    assert body["error"]["code"] == "invalid_track_ids"
    status, body = client.post("/api/health/files/forget", {})
    assert status == 422
    assert body["error"]["code"] == "invalid_track_ids"


def test_forget_does_not_touch_files_outside_the_music_folder(app, tmp_path):
    outside = _copy(tmp_path / "ailleurs", "Externe.m4a")
    track_id = add_track(app, outside, "Externe", "Artiste")

    result = health.forget_missing(app, [track_id])

    assert result["forgotten"] == [] and result["ignored"] == [track_id]
    assert os.path.isfile(outside)
