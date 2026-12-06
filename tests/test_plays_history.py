"""Supprimer un titre ne doit pas effacer la trace de son écoute."""
from melos import models


def _played_track(app, client, title="Boréal"):
    from melos import db
    with app.db() as conn:
        artist = models.upsert_artist(conn, "Artiste")
        album = models.upsert_album(conn, "Disque", artist, 2001)
        track_id, _ = models.save_track(conn, {"title": title, "artist_id": artist, "album_id": album,
                                               "path": f"/tmp/{title}.m4a", "managed": 0, "duration": 180})
    status, _body = client.post("/api/plays", {"track_id": track_id, "seconds": 12, "completed": True})
    return track_id


def test_a_play_keeps_its_label_after_the_track_is_deleted(app, client):
    track_id = _played_track(app, client)
    status, _ = client.post("/api/tracks/delete", {"ids": [track_id], "delete_file": False})
    assert status == 200
    with app.db() as conn:
        row = conn.execute("SELECT track_id, title, artist FROM plays").fetchall()
    assert len(row) == 1
    assert row[0]["track_id"] is None, "la trace survit, détachée du titre"
    assert row[0]["title"] == "Boréal" and row[0]["artist"] == "Artiste"


def test_history_still_opens_after_a_deletion(app, client):
    track_id = _played_track(app, client, "Naha")
    client.post("/api/tracks/delete", {"ids": [track_id], "delete_file": False})
    status, body = client.get("/api/history")
    assert status == 200
    assert isinstance(body.get("items", body.get("groups", [])), list)


def test_home_still_opens_after_a_played_track_is_deleted(app, client):
    """Le 500 vu sur l'Accueil : une écoute détachée ne doit jamais casser une page."""
    track_id = _played_track(app, client, "Au DD")
    client.post("/api/tracks/delete", {"ids": [track_id], "delete_file": False})
    status, body = client.get("/api/home")
    assert status == 200, body
