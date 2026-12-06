"""Suppression groupée : plusieurs morceaux d'un coup, règles de fichier inchangées."""
from melos import models


def _track(app, title, path, managed=1):
    with app.db() as conn:
        artist = models.upsert_artist(conn, "Groupe")
        album = models.upsert_album(conn, "Disque", artist, 2001)
        track_id, _ = models.save_track(conn, {"title": title, "artist_id": artist, "album_id": album,
                                               "path": str(path), "managed": managed, "duration": 100})
    return track_id


def test_bulk_delete_removes_managed_files_and_keeps_imports(app, client, tmp_path):
    music = tmp_path / "music"; music.mkdir()
    outside = tmp_path / "ailleurs"; outside.mkdir()
    dedans = music / "a.m4a"; dedans.write_bytes(b"x")
    dehors = outside / "b.m4a"; dehors.write_bytes(b"y")
    first = _track(app, "Dedans", dedans, managed=1)
    second = _track(app, "Dehors", dehors, managed=0)

    status, body = client.post("/api/tracks/delete", {"ids": [first, second, 99999], "delete_file": True})
    assert status == 200 and body["deleted"] == 2 and body["files"] == 1
    assert not dedans.exists() and dehors.exists()
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0


def test_bulk_delete_refuses_an_empty_selection(app, client):
    status, body = client.post("/api/tracks/delete", {"ids": []})
    assert status == 422 and body["error"]["code"] == "no_tracks"


def test_a_new_track_is_liked_by_default(app):
    """La bibliothèque et les likes ne font qu'un : ce qui entre est aimé."""
    track_id = _track(app, "Nouveau", "/tmp/n.m4a")
    with app.db() as conn:
        assert conn.execute("SELECT liked FROM tracks WHERE id = ?", (track_id,)).fetchone()[0] == 1
