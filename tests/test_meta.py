"""Lot « meta » : relier un fichier déplacé (A6), corriger un album (A12), fusionner deux
artistes (C1), choisir la pochette d’un album (C4), image d’une playlist ou d’un mix (C-29, C-30).

Deux règles gouvernent tout ce fichier : le fichier audio n’est jamais ouvert en écriture (sa
taille et son mtime ne bougent pas), et une image n’entre que si ses premiers octets sont ceux
d’un JPEG, d’un PNG ou d’un WebP.
"""
from __future__ import annotations

import json
import os
import shutil
import struct
import zlib
from pathlib import Path

import pytest

from conftest import FIXTURES, add_track
from melos import covers, custom_mixes, db, health, library

TRACK_KEYS = {
    "id", "title", "artist", "artist_id", "artist_credit", "album", "album_id", "track_no",
    "disc_no", "year", "duration", "cover", "liked", "muted", "removed_at", "source", "yt_id",
    "play_count", "added_at", "last_played_at", "stream", "deletable", "gain",
}


def _png(width: int = 64, height: int = 64) -> bytes:
    """Un PNG valide, sans dépendance : en-tête, IHDR, une bande de pixels, IEND."""
    raw = b"".join(b"\x00" + b"\x10\x20\x30" * width for _ in range(height))

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _copy(directory: Path, name: str, source: str = "tone-a.m4a") -> Path:
    target = directory / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / source, target)
    return target


def _snapshot(path: Path) -> tuple[int, int, bytes]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, path.read_bytes()


def _post_image(client, path: str, data: bytes, content_type: str) -> tuple[int, dict | None]:
    """Téléverse un corps brut et rend (statut, JSON) : le client de test rend trois valeurs."""
    status, headers, payload = client.post(path, data, headers={"Content-Type": content_type},
                                           raw=True)
    body = None
    if payload and headers.get("content-type", "").startswith("application/json"):
        body = json.loads(payload)
    return status, body


def _row(app, track_id: int) -> dict:
    with app.db() as conn:
        return dict(conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone())


def _artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()[0])


def _album_id(app, title: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM albums WHERE title = ?", (title,)).fetchone()[0])


# ---------------------------------------------------------------- schéma 13

def test_schema_13_declares_cover_lock_and_images(app):
    with app.db() as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        album_cols = {r[1]: r for r in conn.execute("PRAGMA table_info(albums)")}
        playlist_cols = {r[1] for r in conn.execute("PRAGMA table_info(playlists)")}
        mix_cols = {r[1] for r in conn.execute("PRAGMA table_info(custom_mixes)")}
    assert version == db.SCHEMA_VERSION >= 13
    assert "cover_locked" in album_cols
    assert "image" in playlist_cols
    assert "image" in mix_cols


# ---------------------------------------------------------------- A6 · relier un fichier

def test_relink_follows_the_moved_file_and_keeps_the_row(app, client, tmp_path):
    music = app.music_dir()
    path = _copy(music, "01 Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque")
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1, play_count = 7 WHERE id = ?", (track_id,))
    before = _row(app, track_id)
    moved = music / "Album renomme" / "01 Aube.m4a"
    moved.parent.mkdir()
    path.rename(moved)

    status, body = client.post(f"/api/tracks/{track_id}/relink", {"path": str(moved)})

    assert status == 200
    assert set(body["track"]) == TRACK_KEYS
    row = _row(app, track_id)
    assert row["path"] == str(moved)
    assert row["size"] == moved.stat().st_size
    assert row["mtime"] == pytest.approx(moved.stat().st_mtime)
    assert row["liked"] == 1 and row["play_count"] == 7
    assert row["added_at"] == before["added_at"] and row["duration"] == before["duration"]
    assert moved.exists() and moved.read_bytes() == (FIXTURES / "tone-a.m4a").read_bytes()
    assert [m["id"] for m in health.missing_files(app)] == []


def test_relink_leaves_the_audio_file_exactly_as_it_was(app, client, tmp_path):
    music = app.music_dir()
    path = _copy(music, "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures")
    moved = tmp_path / "ailleurs" / "Aube.m4a"
    moved.parent.mkdir()
    path.rename(moved)
    before = _snapshot(moved)

    status, _ = client.post(f"/api/tracks/{track_id}/relink", {"path": str(moved)})

    assert status == 200
    assert _snapshot(moved) == before


def test_relink_outside_the_music_folder_is_not_deletable(app, client, tmp_path):
    music = app.music_dir()
    path = _copy(music, "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures", managed=1)
    outside = tmp_path / "externe" / "Aube.m4a"
    outside.parent.mkdir()
    path.rename(outside)

    status, body = client.post(f"/api/tracks/{track_id}/relink", {"path": str(outside)})

    assert status == 200
    assert _row(app, track_id)["managed"] == 0
    assert body["track"]["deletable"] is False


def test_relink_unknown_track_is_not_found(app, client, tmp_path):
    path = _copy(tmp_path / "originaux", "Aube.m4a")
    status, body = client.post("/api/tracks/9999/relink", {"path": str(path)})
    assert status == 404
    assert body["error"]["code"] == "track_not_found"


@pytest.mark.parametrize("bad", [None, "", "   ", 12])
def test_relink_refuses_an_empty_path(app, client, tmp_path, bad):
    path = _copy(tmp_path / "originaux", "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures")
    status, body = client.post(f"/api/tracks/{track_id}/relink", {"path": bad})
    assert status == 422
    assert body["error"]["code"] == "path_invalid"


def test_relink_refuses_a_missing_file(app, client, tmp_path):
    path = _copy(tmp_path / "originaux", "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures")
    status, body = client.post(f"/api/tracks/{track_id}/relink",
                               {"path": str(tmp_path / "absent.m4a")})
    assert status == 422
    assert body["error"]["code"] == "path_invalid"
    assert "introuvable" in body["error"]["message"]


def test_relink_refuses_a_directory(app, client, tmp_path):
    path = _copy(tmp_path / "originaux", "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures")
    folder = tmp_path / "un-dossier.m4a"
    folder.mkdir()
    status, body = client.post(f"/api/tracks/{track_id}/relink", {"path": str(folder)})
    assert status == 422
    assert body["error"]["code"] == "path_invalid"


def test_relink_refuses_a_format_ios_cannot_play(app, client, tmp_path):
    path = _copy(tmp_path / "originaux", "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures")
    opus = _copy(tmp_path / "ailleurs", "Aube.opus", "tone-d.opus")
    status, body = client.post(f"/api/tracks/{track_id}/relink", {"path": str(opus)})
    assert status == 422
    assert body["error"]["code"] == "format_unsupported"


def test_relink_refuses_a_file_another_track_already_owns(app, client, tmp_path):
    folder = tmp_path / "originaux"
    first = _copy(folder, "Aube.m4a")
    second = _copy(folder, "Brume.m4a")
    add_track(app, first, "Aube", "Les Fixtures")
    other = add_track(app, second, "Brume", "Les Fixtures")

    status, body = client.post(f"/api/tracks/{other}/relink", {"path": str(first)})

    assert status == 409
    assert body["error"]["code"] == "path_in_use"


def test_relink_refuses_a_file_another_track_owns_through_a_symlink(app, client, tmp_path):
    folder = tmp_path / "originaux"
    first = _copy(folder, "Aube.m4a")
    add_track(app, first, "Aube", "Les Fixtures")
    link = tmp_path / "lien.m4a"
    link.symlink_to(first)
    moved = _copy(folder, "Brume.m4a")
    other = add_track(app, moved, "Brume", "Les Fixtures")
    moved.unlink()

    status, body = client.post(f"/api/tracks/{other}/relink", {"path": str(link)})

    assert status == 409
    assert body["error"]["code"] == "path_in_use"


def test_relink_refuses_a_file_of_another_duration(app, client, tmp_path):
    path = _copy(tmp_path / "originaux", "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures", duration=600.0)
    moved = tmp_path / "ailleurs" / "Aube.m4a"
    moved.parent.mkdir()
    path.rename(moved)

    status, body = client.post(f"/api/tracks/{track_id}/relink", {"path": str(moved)})

    assert status == 422
    assert body["error"]["code"] == "duration_mismatch"
    assert body["error"]["message"] == "Ce fichier ne semble pas être le même morceau (durée différente)."
    assert _row(app, track_id)["path"] == str(path)


def test_relink_accepts_a_duration_within_five_seconds(app, client, tmp_path):
    path = _copy(tmp_path / "originaux", "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures", duration=7.5)  # lu : 3,02 s
    moved = tmp_path / "ailleurs" / "Aube.m4a"
    moved.parent.mkdir()
    path.rename(moved)

    status, _ = client.post(f"/api/tracks/{track_id}/relink", {"path": str(moved)})

    assert status == 200


def test_relink_folder_repairs_a_renamed_folder(app, client, tmp_path):
    music = app.music_dir()
    old = music / "Disque"
    first = _copy(old, "01 Aube.m4a")
    second = _copy(old, "02 Brume.mp3", "tone-b.mp3")
    first_id = add_track(app, first, "Aube", "Les Fixtures")
    second_id = add_track(app, second, "Brume", "Les Fixtures")
    renamed = music / "Disque renomme"
    old.rename(renamed)

    status, body = client.post("/api/tracks/relink-folder", {"from": str(old), "to": str(renamed)})

    assert status == 200
    assert body == {"relinked": 2, "missing": 0}
    assert _row(app, first_id)["path"] == str(renamed / "01 Aube.m4a")
    assert _row(app, second_id)["path"] == str(renamed / "02 Brume.mp3")
    assert health.missing_files(app) == []


def test_relink_folder_counts_the_files_still_missing(app, client, tmp_path):
    music = app.music_dir()
    old = music / "Disque"
    kept = _copy(old, "01 Aube.m4a")
    lost = _copy(old, "02 Brume.mp3", "tone-b.mp3")
    add_track(app, kept, "Aube", "Les Fixtures")
    add_track(app, lost, "Brume", "Les Fixtures")
    renamed = music / "Disque renomme"
    old.rename(renamed)
    (renamed / "02 Brume.mp3").unlink()

    status, body = client.post("/api/tracks/relink-folder", {"from": str(old), "to": str(renamed)})

    assert status == 200
    assert body == {"relinked": 1, "missing": 1}


def test_relink_folder_needs_both_paths(app, client):
    status, body = client.post("/api/tracks/relink-folder", {"from": "", "to": "/tmp/x"})
    assert status == 422
    assert body["error"]["code"] == "path_invalid"
    status, body = client.post("/api/tracks/relink-folder", {"from": "/tmp/x"})
    assert status == 422 and body["error"]["code"] == "path_invalid"


# ---------------------------------------------------------------- A12 · corriger un album

def _album_with_two_tracks(app, tmp_path, title="Premier Disque", artist="Les Fixtures"):
    folder = tmp_path / "originaux"
    first = _copy(folder, "01 Aube.m4a")
    second = _copy(folder, "02 Brume.m4a", "tone-b.mp3")
    first_id = add_track(app, first, "Aube", artist, title, track_no=1)
    second_id = add_track(app, second, "Brume", artist, title, track_no=2)
    return _album_id(app, title), first_id, second_id, first, second


def test_album_patch_renames_the_album_and_its_year(app, client, tmp_path):
    album_id, first_id, _, first, second = _album_with_two_tracks(app, tmp_path)
    before = (_snapshot(first), _snapshot(second))

    status, body = client.patch(f"/api/albums/{album_id}", {"title": "Second Disque", "year": 2001})

    assert status == 200
    album = body["album"]
    assert album["title"] == "Second Disque"
    assert album["year"] == 2001
    assert album["track_count"] == 2
    assert (_snapshot(first), _snapshot(second)) == before
    with app.db() as conn:
        assert conn.execute("SELECT title_key FROM albums WHERE id = ?",
                            (album_id,)).fetchone()[0] == "second disque"


def test_album_patch_moves_the_tracks_to_the_new_artist(app, client, tmp_path):
    album_id, first_id, second_id, _, _ = _album_with_two_tracks(app, tmp_path)

    status, body = client.patch(f"/api/albums/{album_id}", {"artist": "Autre Groupe"})

    assert status == 200
    assert body["album"]["artist"] == "Autre Groupe"
    new_artist = _artist_id(app, "Autre Groupe")
    for track_id in (first_id, second_id):
        row = _row(app, track_id)
        assert row["artist_id"] == new_artist
        assert row["artist_credit"] == "Autre Groupe"
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM artists WHERE name = ?",
                            ("Les Fixtures",)).fetchone()[0] == 0


def test_album_patch_refuses_a_name_already_taken_for_that_artist(app, client, tmp_path):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    other = _copy(tmp_path / "originaux", "Cime.flac", "tone-c.flac")
    add_track(app, other, "Cime", "Les Fixtures", "Second Disque")

    status, body = client.patch(f"/api/albums/{album_id}", {"title": "Second Disque"})

    assert status == 409
    assert body["error"]["code"] == "album_exists"
    assert body["error"]["message"] == "Un album de ce nom existe déjà pour cet artiste."
    with app.db() as conn:
        assert conn.execute("SELECT title FROM albums WHERE id = ?",
                            (album_id,)).fetchone()[0] == "Premier Disque"


def test_album_patch_accepts_the_title_of_another_artist(app, client, tmp_path):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    other = _copy(tmp_path / "originaux", "Cime.flac", "tone-c.flac")
    add_track(app, other, "Cime", "Autre Groupe", "Second Disque")

    status, body = client.patch(f"/api/albums/{album_id}", {"title": "Second Disque"})

    assert status == 200
    assert body["album"]["title"] == "Second Disque"


@pytest.mark.parametrize("title", ["", "   ", 12, None])
def test_album_patch_refuses_an_empty_title(app, client, tmp_path, title):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    status, body = client.patch(f"/api/albums/{album_id}", {"title": title})
    assert status == 422
    assert body["error"]["code"] == "title_invalid"


@pytest.mark.parametrize("year", ["mille", 1998.5, True, -1])
def test_album_patch_refuses_a_bad_year(app, client, tmp_path, year):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    status, body = client.patch(f"/api/albums/{album_id}", {"year": year})
    assert status == 422
    assert body["error"]["code"] == "year_invalid"


def test_album_patch_clears_the_year(app, client, tmp_path):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE albums SET year = 1999 WHERE id = ?", (album_id,))

    status, body = client.patch(f"/api/albums/{album_id}", {"year": ""})

    assert status == 200
    assert body["album"]["year"] is None


def test_album_patch_refuses_an_unknown_field_and_an_empty_body(app, client, tmp_path):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    status, body = client.patch(f"/api/albums/{album_id}", {"cover": "x.png"})
    assert status == 422 and body["error"]["code"] == "unknown_field"
    status, body = client.patch(f"/api/albums/{album_id}", {})
    assert status == 422 and body["error"]["code"] == "no_fields"


def test_album_patch_unknown_album_is_not_found(client):
    status, body = client.patch("/api/albums/9999", {"title": "X"})
    assert status == 404
    assert body["error"]["code"] == "album_not_found"


# ---------------------------------------------------------------- C1 · fusion d’artistes

def _merge_fixture(app, tmp_path):
    """Deux artistes, un album de même titre chacun, un titre chacun, un suivi et un mix."""
    folder = tmp_path / "originaux"
    first = _copy(folder, "01 Aube.m4a")
    second = _copy(folder, "02 Brume.m4a", "tone-b.mp3")
    third = _copy(folder, "03 Cime.flac", "tone-c.flac")
    old_track = add_track(app, first, "Aube", "Ancien Nom", "Commun")
    moved_track = add_track(app, second, "Brume", "Ancien Nom", "Propre")
    kept_track = add_track(app, third, "Cime", "Nouveau Nom", "Commun")
    old_id, new_id = _artist_id(app, "Ancien Nom"), _artist_id(app, "Nouveau Nom")
    with app.db() as conn:
        conn.execute("UPDATE tracks SET artist_credit = 'Ancien Nom' WHERE id IN (?, ?)",
                     (old_track, moved_track))
        conn.execute("UPDATE artists SET deezer_id = 222, image_url = 'https://i.scdn.co/x.jpg', "
                     "liked = 1, liked_at = '2026-11-02T08:00:00Z', radar_release_date = '2026-10-01' "
                     "WHERE id = ?", (old_id,))
        conn.execute("UPDATE artists SET deezer_id = 333 WHERE id = ?", (new_id,))
    mix = custom_mixes.create(app, "Mix des deux", [old_id, new_id])
    return {"old": old_id, "new": new_id, "old_track": old_track, "moved_track": moved_track,
            "kept_track": kept_track, "mix": mix["id"]}


def test_merge_preview_counts_tracks_albums_and_conflicts(app, client, tmp_path):
    fixture = _merge_fixture(app, tmp_path)

    status, body = client.get(
        f"/api/artists/{fixture['old']}/merge-preview?into={fixture['new']}")

    assert status == 200
    assert body["from"]["id"] == fixture["old"] and body["from"]["name"] == "Ancien Nom"
    assert body["into"]["id"] == fixture["new"] and body["into"]["name"] == "Nouveau Nom"
    assert body["tracks"] == 2 and body["albums"] == 2
    assert body["conflicts"] == ["Commun"]


def test_merge_moves_tracks_and_merges_the_conflicting_album(app, client, tmp_path):
    fixture = _merge_fixture(app, tmp_path)

    status, body = client.post(f"/api/artists/{fixture['old']}/merge", {"into": fixture["new"]})

    assert status == 200
    assert body["artist"]["id"] == fixture["new"]
    assert body["artist"]["track_count"] == 3
    for track_id in (fixture["old_track"], fixture["moved_track"], fixture["kept_track"]):
        assert _row(app, track_id)["artist_id"] == fixture["new"]
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM artists WHERE id = ?",
                            (fixture["old"],)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM albums WHERE title = 'Commun'").fetchone()[0] == 1
        album_id = conn.execute("SELECT id FROM albums WHERE title = 'Commun'").fetchone()[0]
        assert conn.execute("SELECT COUNT(*) FROM tracks WHERE album_id = ?",
                            (album_id,)).fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM albums WHERE title = 'Propre' AND artist_id = ?",
                            (fixture["new"],)).fetchone()[0] == 1


def test_merge_rewrites_only_the_credit_that_was_the_old_name(app, client, tmp_path):
    fixture = _merge_fixture(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET artist_credit = 'Ancien Nom (invité)' WHERE id = ?",
                     (fixture["moved_track"],))

    status, _ = client.post(f"/api/artists/{fixture['old']}/merge", {"into": fixture["new"]})

    assert status == 200
    assert _row(app, fixture["old_track"])["artist_credit"] == "Nouveau Nom"
    assert _row(app, fixture["moved_track"])["artist_credit"] == "Ancien Nom (invité)"


def test_merge_moves_the_like_to_the_kept_artist(app, client, tmp_path):
    fixture = _merge_fixture(app, tmp_path)

    status, _ = client.post(f"/api/artists/{fixture['old']}/merge", {"into": fixture["new"]})

    assert status == 200
    with app.db() as conn:
        rows = conn.execute("SELECT id, liked, liked_at FROM artists WHERE liked = 1").fetchall()
    assert [(r[0], r[2]) for r in rows] == [(fixture["new"], "2026-11-02T08:00:00Z")]


def test_merge_keeps_the_earliest_like_when_both_artists_were_liked(app, client, tmp_path):
    fixture = _merge_fixture(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE artists SET liked = 1, liked_at = '2026-11-20T08:00:00Z', "
                     "radar_release_date = '2026-11-15' WHERE id = ?", (fixture["new"],))

    status, _ = client.post(f"/api/artists/{fixture['old']}/merge", {"into": fixture["new"]})

    assert status == 200
    with app.db() as conn:
        rows = conn.execute("SELECT id, liked_at, deezer_id, radar_release_date FROM artists "
                            "WHERE liked = 1").fetchall()
    assert len(rows) == 1 and rows[0]["id"] == fixture["new"]
    assert rows[0]["liked_at"] == "2026-11-02T08:00:00Z" and rows[0]["deezer_id"] == 333
    assert rows[0]["radar_release_date"] == "2026-11-15", "l’artiste gardé garde son propre repère"


def test_merge_moves_the_mix_artist_without_duplicating_it(app, client, tmp_path):
    fixture = _merge_fixture(app, tmp_path)

    status, _ = client.post(f"/api/artists/{fixture['old']}/merge", {"into": fixture["new"]})

    assert status == 200
    with app.db() as conn:
        rows = conn.execute("SELECT artist_id FROM custom_mix_artists WHERE mix_id = ?",
                            (fixture["mix"],)).fetchall()
    assert [r[0] for r in rows] == [fixture["new"]]
    detail = custom_mixes.detail(app, fixture["mix"])
    assert [a["id"] for a in detail["mix"]["artists"]] == [fixture["new"]]


def test_merge_keeps_the_target_deezer_id_and_takes_the_missing_image(app, client, tmp_path):
    fixture = _merge_fixture(app, tmp_path)

    status, body = client.post(f"/api/artists/{fixture['old']}/merge", {"into": fixture["new"]})

    assert status == 200
    assert body["artist"]["deezer_id"] == 333  # celui de `into` est gardé
    assert body["artist"]["image"] is not None  # l’image manquante vient de l’ancien
    with app.db() as conn:
        row = conn.execute("SELECT deezer_id, image_url FROM artists WHERE id = ?",
                           (fixture["new"],)).fetchone()
    assert row["deezer_id"] == 333
    assert row["image_url"] == "https://i.scdn.co/x.jpg"


def test_merge_into_itself_is_refused(app, client):
    path = _copy(Path(app.music_dir()), "Aube.m4a")
    add_track(app, path, "Aube", "Les Fixtures")
    artist = _artist_id(app, "Les Fixtures")

    status, body = client.post(f"/api/artists/{artist}/merge", {"into": artist})
    assert status == 422
    assert body["error"]["code"] == "same_artist"

    status, body = client.get(f"/api/artists/{artist}/merge-preview?into={artist}")
    assert status == 422
    assert body["error"]["code"] == "same_artist"


def test_merge_with_an_unknown_artist_is_not_found(app, client):
    status, body = client.post("/api/artists/9999/merge", {"into": 1})
    assert status == 404
    assert body["error"]["code"] == "artist_not_found"
    status, body = client.get("/api/artists/1/merge-preview?into=9999")
    assert status == 404
    assert body["error"]["code"] == "artist_not_found"


# ---------------------------------------------------------------- C4 · pochette choisie

def test_album_cover_upload_changes_the_album_and_its_tracks(app, client, tmp_path):
    album_id, first_id, _, first, second = _album_with_two_tracks(app, tmp_path)
    before = (_snapshot(first), _snapshot(second))
    with app.db() as conn:  # une pochette de titre qui l’emporterait au rendu
        conn.execute("UPDATE tracks SET cover = 'ancienne.png' WHERE id = ?", (first_id,))

    status, body = _post_image(client, f"/api/albums/{album_id}/cover", _png(), "image/png")

    assert status == 200
    cover = body["album"]["cover"]
    assert cover and cover.startswith("/media/covers/") and cover.endswith(".png")
    name = cover.rsplit("/", 1)[-1]
    assert (app.config.covers_dir / name).is_file()
    assert (_snapshot(first), _snapshot(second)) == before

    read_status, detail = client.get(f"/api/albums/{album_id}")
    assert read_status == 200
    assert detail["album"]["cover"] == cover
    assert all(track["cover"] == cover for track in detail["tracks"])


def test_album_cover_is_locked_against_the_automatic_repair(app, client, tmp_path, monkeypatch):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    # Une image choisie peut être de travers (ici 400 × 225) : sans verrou, la réparation la
    # jugerait « pas carrée » et la remplacerait par la pochette du catalogue.
    status, _ = _post_image(client, f"/api/albums/{album_id}/cover", _png(400, 225), "image/png")
    assert status == 200
    with app.db() as conn:
        chosen = conn.execute("SELECT cover, cover_locked FROM albums WHERE id = ?",
                              (album_id,)).fetchone()
    assert chosen["cover_locked"] == 1
    assert covers.cover_is_square(app.config.covers_dir, chosen["cover"]) is False

    fetched: list[str] = []

    def fake_remote(covers_dir, url):
        fetched.append(url)
        name = covers.save_cover(covers_dir, _png(640, 640))
        return name, _png(640, 640)

    monkeypatch.setattr(library.covers, "save_remote_cover", fake_remote)

    library._remember_album(app, album_id, 42, {"cover": "https://e-cdns-images.dzcdn.net/a.jpg"})

    with app.db() as conn:
        after = conn.execute("SELECT cover, cover_locked, deezer_id FROM albums WHERE id = ?",
                             (album_id,)).fetchone()
    assert fetched == [], "une pochette choisie ne se fait jamais remplacer"
    assert after["cover"] == chosen["cover"] and after["cover_locked"] == 1
    assert after["deezer_id"] == 42  # la fiche catalogue est quand même retenue


def test_automatic_repair_still_replaces_an_unlocked_cover(app, monkeypatch):
    path = _copy(Path(app.music_dir()), "Aube.m4a")
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque")
    album_id = _album_id(app, "Premier Disque")
    with app.db() as conn:
        conn.execute("UPDATE albums SET cover = 'vignette.png' WHERE id = ?", (album_id,))
    app.config.covers_dir.mkdir(parents=True, exist_ok=True)
    (app.config.covers_dir / "vignette.png").write_bytes(_png(400, 225))  # pas carrée
    called: list[str] = []

    def fake_remote(covers_dir, url):
        called.append(url)
        name = covers.save_cover(covers_dir, _png(640, 640))
        return name, _png(640, 640)

    monkeypatch.setattr(library.covers, "save_remote_cover", fake_remote)

    library._remember_album(app, album_id, 42, {"cover": "https://e-cdns-images.dzcdn.net/a.jpg"})

    assert called == ["https://e-cdns-images.dzcdn.net/a.jpg"]
    with app.db() as conn:
        assert conn.execute("SELECT cover FROM albums WHERE id = ?",
                            (album_id,)).fetchone()[0] != "vignette.png"
        assert conn.execute("SELECT cover FROM tracks WHERE id = ?", (track_id,)).fetchone()[0] is None


def test_album_cover_refuses_bytes_that_are_not_an_image(app, client, tmp_path):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)

    status, body = _post_image(client, f"/api/albums/{album_id}/cover", b"pas une image", "image/png")

    assert status == 422
    assert body["error"]["code"] == "image_invalid"
    assert "image" in body["error"]["message"].lower()
    assert list(app.config.covers_dir.glob("*")) == []


def test_album_cover_refuses_more_than_eight_megabytes(app, client, tmp_path):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    too_big = b"\x89PNG\r\n\x1a\n" + b"0" * (8 * 1024 * 1024)

    status, body = _post_image(client, f"/api/albums/{album_id}/cover", too_big, "image/png")

    assert status == 413
    assert body["error"]["code"] == "image_too_large"
    assert "8 Mo" in body["error"]["message"]
    assert list(app.config.covers_dir.glob("*")) == []


def test_album_cover_refuses_an_empty_body(app, client, tmp_path):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    status, body = _post_image(client, f"/api/albums/{album_id}/cover", b"", "image/png")
    assert status == 422
    assert body["error"]["code"] == "image_missing"


def test_album_cover_accepts_an_image_from_an_allowed_host(app, client, tmp_path, monkeypatch):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)
    monkeypatch.setattr("melos.covers.fetch_image", lambda url, timeout=8.0: (_png(), "image/png"))

    status, body = client.post(f"/api/albums/{album_id}/cover",
                               {"url": "https://e-cdns-images.dzcdn.net/images/cover/x/500x500.jpg"})

    assert status == 200
    assert body["album"]["cover"].startswith("/media/covers/")


def test_album_cover_refuses_an_image_from_another_site(app, client, tmp_path):
    album_id, _, _, _, _ = _album_with_two_tracks(app, tmp_path)

    status, body = client.post(f"/api/albums/{album_id}/cover", {"url": "https://exemple.fr/x.jpg"})

    assert status == 422
    assert body["error"]["code"] == "image_host_refused"


def test_album_cover_unknown_album_is_not_found(client):
    status, body = _post_image(client, "/api/albums/9999/cover", _png(), "image/png")
    assert status == 404
    assert body["error"]["code"] == "album_not_found"


# ---------------------------------------------------------------- C-29 · image d’une playlist

def _playlist(app, client, name="Ma playlist") -> int:
    status, body = client.post("/api/playlists", {"name": name})
    assert status == 200
    return body["playlist"]["id"]


def test_playlist_image_upload_and_clear(app, client):
    playlist_id = _playlist(app, client)

    status, body = _post_image(client, f"/api/playlists/{playlist_id}/image", _png(), "image/png")

    assert status == 200
    image = body["playlist"]["image"]
    assert image and image.startswith("/media/covers/")
    assert (app.config.covers_dir / image.rsplit("/", 1)[-1]).is_file()

    status, body = client.delete(f"/api/playlists/{playlist_id}/image")

    assert status == 200
    assert body["playlist"]["image"] is None


def test_playlist_without_image_has_the_null_field(app, client):
    playlist_id = _playlist(app, client)
    status, body = client.get(f"/api/playlists/{playlist_id}")
    assert status == 200
    assert body["playlist"]["image"] is None


def test_playlist_image_refuses_a_bad_file_and_a_locked_playlist(app, client):
    playlist_id = _playlist(app, client)

    status, body = _post_image(client, f"/api/playlists/{playlist_id}/image", b"RIFF0000WAVE", "image/webp")
    assert status == 422
    assert body["error"]["code"] == "image_invalid"

    with app.db() as conn:
        radar = conn.execute("SELECT id FROM playlists WHERE kind = 'radar'").fetchone()[0]
    status, body = _post_image(client, f"/api/playlists/{radar}/image", _png(), "image/png")
    assert status == 409
    assert body["error"]["code"] == "playlist_locked"


def test_playlist_image_unknown_playlist_is_not_found(client):
    status, body = _post_image(client, "/api/playlists/9999/image", _png(), "image/png")
    assert status == 404
    assert body["error"]["code"] == "playlist_not_found"


# ---------------------------------------------------------------- C-30 · image et mosaïque d’un mix

def _mix_with_pictures(app, tmp_path, count: int = 2) -> tuple[int, list[int]]:
    artists: list[int] = []
    for index in range(count):
        path = _copy(tmp_path / "originaux", f"p{index}.m4a")
        add_track(app, path, f"Titre {index}", f"Artiste {index}")
        artists.append(_artist_id(app, f"Artiste {index}"))
    with app.db() as conn:
        for index, artist_id in enumerate(artists):
            conn.execute("UPDATE artists SET image_url = ? WHERE id = ?",
                         (f"https://i.scdn.co/image/{index}", artist_id))
    mix = custom_mixes.create(app, "Mon mix", artists)
    return mix["id"], artists


def test_mix_pictures_are_the_proxied_photos_of_its_artists(app):
    path = _copy(Path(app.music_dir()), "a.m4a")
    add_track(app, path, "Aube", "Alpha")
    alpha = _artist_id(app, "Alpha")
    with app.db() as conn:
        conn.execute("UPDATE artists SET image_url = 'https://i.scdn.co/image/alpha' WHERE id = ?",
                     (alpha,))
    mix = custom_mixes.create(app, "Un seul", [alpha])

    summary = custom_mixes.detail(app, mix["id"])["mix"]

    assert summary["pictures"] == ["/api/image?u=https%3A%2F%2Fi.scdn.co%2Fimage%2Falpha"]
    assert summary["image"] is None


def test_mix_pictures_stop_at_four(app, tmp_path):
    mix_id, _ = _mix_with_pictures(app, tmp_path, count=6)
    summary = custom_mixes.detail(app, mix_id)["mix"]
    assert len(summary["pictures"]) == 4
    assert all(url.startswith("/api/image?u=") for url in summary["pictures"])


def test_mix_image_upload_and_clear(app, client, tmp_path):
    mix_id, _ = _mix_with_pictures(app, tmp_path)

    status, body = _post_image(client, f"/api/custom-mixes/{mix_id}/image", _png(), "image/png")

    assert status == 200
    image = body["mix"]["image"]
    assert image and image.startswith("/media/covers/")
    assert (app.config.covers_dir / image.rsplit("/", 1)[-1]).is_file()
    assert body["mix"]["pictures"], "la mosaïque reste disponible"

    status, body = client.delete(f"/api/custom-mixes/{mix_id}/image")

    assert status == 200
    assert body["mix"]["image"] is None


def test_mix_image_refuses_a_bad_file_and_an_unknown_mix(app, client, tmp_path):
    mix_id, _ = _mix_with_pictures(app, tmp_path)

    status, body = _post_image(client, f"/api/custom-mixes/{mix_id}/image", b"\x00\x01\x02", "image/jpeg")
    assert status == 422
    assert body["error"]["code"] == "image_invalid"

    status, body = _post_image(client, "/api/custom-mixes/9999/image", _png(), "image/png")
    assert status == 404
    assert body["error"]["code"] == "custom_mix_not_found"


def test_cover_cache_never_evicts_a_playlist_or_mix_image(app, client, tmp_path):
    """Une image choisie compte comme une pochette référencée : le plafond ne l’efface pas."""
    playlist_id = _playlist(app, client)
    _post_image(client, f"/api/playlists/{playlist_id}/image", _png(70, 70), "image/png")
    mix_id, _ = _mix_with_pictures(app, tmp_path)
    _post_image(client, f"/api/custom-mixes/{mix_id}/image", _png(80, 80), "image/png")

    with app.db() as conn:
        referenced = covers.referenced_cover_names(conn)
    stored = {path.name for path in app.config.covers_dir.glob("*")}
    assert stored and stored <= referenced

    assert covers.prune_covers(app.config.covers_dir, referenced, limit_bytes=1) == []
    assert {path.name for path in app.config.covers_dir.glob("*")} == stored


# ---------------------------------------------------------------- le fichier ne bouge jamais

def test_album_edits_never_move_nor_rename_an_audio_file(app, client, tmp_path, monkeypatch):
    """Le verrou du lot : ni PATCH d’album ni pochette choisie ne déplacent un fichier audio."""
    album_id, _, _, first, second = _album_with_two_tracks(app, tmp_path)
    before = (_snapshot(first), _snapshot(second))

    def forbidden(*_args, **_kwargs):
        raise AssertionError("un fichier audio ne se déplace ni ne se renomme jamais")

    monkeypatch.setattr(os, "rename", forbidden)
    monkeypatch.setattr(shutil, "move", forbidden)

    status, _ = client.patch(f"/api/albums/{album_id}", {"title": "Renommé", "year": 2001})
    assert status == 200
    status, _ = _post_image(client, f"/api/albums/{album_id}/cover", _png(), "image/png")
    assert status == 200

    assert (_snapshot(first), _snapshot(second)) == before
    assert first.exists() and second.exists()


def test_the_radar_playlist_refuses_every_write_not_only_its_name(app, client):
    """Une playlist gérée par Melos ne se modifie par aucune route : ni nom, ni morceaux, ni ordre."""
    with app.db() as conn:
        radar = conn.execute("SELECT id FROM playlists WHERE kind = 'radar'").fetchone()[0]
        _tid = conn.execute("SELECT id FROM tracks ORDER BY id LIMIT 1").fetchone()
    track_id = _tid[0] if _tid else 1
    refusals = [
        ("PATCH", f"/api/playlists/{radar}", {"name": "Intruse"}),
        ("POST", f"/api/playlists/{radar}/tracks", {"track_ids": [track_id]}),
        ("DELETE", f"/api/playlists/{radar}/tracks/{track_id}", None),
        ("PUT", f"/api/playlists/{radar}/order", {"track_ids": [track_id]}),
        ("DELETE", f"/api/playlists/{radar}", None),
    ]
    for method, path, body in refusals:
        status, payload = client.request(method, path, body)
        assert status == 409, (method, path, status, payload)
        assert payload["error"]["code"] == "playlist_locked", (method, path, payload)


def test_the_downloader_itself_may_fill_the_radar(app):
    """Le verrou vise le geste de l’utilisateur ; la file de Melos verse ses trouvailles dans le Radar."""
    from melos import playlists
    from melos.http import HttpError
    a = add_track(app, Path("/tmp/radar-a.m4a"), "Atlas", "Brume Électrique")
    b = add_track(app, Path("/tmp/radar-b.m4a"), "Méridien", "Brume Électrique")
    with app.db() as conn:
        radar = conn.execute("SELECT id FROM playlists WHERE kind = 'radar'").fetchone()[0]
        ids = [r[0] for r in conn.execute(
            "SELECT t.id FROM tracks t WHERE t.id NOT IN (SELECT track_id FROM playlist_tracks "
            "WHERE playlist_id = ?) LIMIT 2", (radar,)).fetchall()]
        assert sorted(ids) == sorted([a, b])
        assert playlists.add_tracks(conn, radar, [ids[0]], internal=True) == 1
        with pytest.raises(HttpError) as refused:
            playlists.add_tracks(conn, radar, [ids[1]])
    assert refused.value.code == "playlist_locked"
