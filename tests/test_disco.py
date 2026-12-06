"""La fiche d'un album Deezer montre sa tracklist et ce qui manque déjà dans la bibliothèque."""
from melos import models


class FakeDeezer:
    enabled = True

    def __init__(self, payload):
        self.payload = payload

    def album(self, album_id):
        return self.payload


ALBUM = {
    "id": 900, "title": "Le Monde Chico", "artist": "PNL", "cover": None, "release_date": "2015-10-30",
    "tracks": [
        {"id": 1, "title": "Le monde ou rien", "duration": 256, "track_no": 1, "disc_no": 1},
        {"id": 2, "title": "Autre monde", "duration": 256, "track_no": 2, "disc_no": 1},
        {"id": 3, "title": "Hasta la vista", "duration": 267, "track_no": 3, "disc_no": 1},
    ],
}


def test_album_without_any_track_in_the_library(app, client):
    app.deezer = FakeDeezer(ALBUM)
    status, body = client.get("/api/deezer/albums/900")
    assert status == 200 and body["album"]["in_library"] is False and body["missing"] == 3
    assert [t["title"] for t in body["tracks"]] == ["Le monde ou rien", "Autre monde", "Hasta la vista"]
    assert all(t["in_library"] is False for t in body["tracks"])


def test_partially_downloaded_album_says_which_tracks_are_present(app, client):
    app.deezer = FakeDeezer(ALBUM)
    with app.db() as conn:
        artist = models.upsert_artist(conn, "PNL")
        album = models.upsert_album(conn, "Le Monde Chico", artist, 2015)
        conn.execute("UPDATE albums SET deezer_id = 900 WHERE id = ?", (album,))
        models.save_track(conn, {"title": "Autre monde", "artist_id": artist, "album_id": album,
                                 "path": "/tmp/autre.m4a", "deezer_id": 2, "duration": 256})
    status, body = client.get("/api/deezer/albums/900")
    assert body["album"]["in_library"] is True and body["missing"] == 2
    present = [t["title"] for t in body["tracks"] if t["in_library"]]
    assert present == ["Autre monde"]


def test_unknown_deezer_album_is_a_french_404(app, client):
    app.deezer = FakeDeezer(None)
    status, body = client.get("/api/deezer/albums/900")
    assert status == 404 and body["error"]["code"] == "album_not_found"
