"""Le contrôle de bibliothèque repère un fichier dont la vidéo n'est pas le bon morceau."""
from melos import verify
from melos.ytmusic import CatalogUnavailable


class FakeYT:
    def __init__(self, videos):
        self.videos = videos
        self.calls = []

    def video(self, video_id):
        self.calls.append(video_id)
        value = self.videos.get(video_id)
        if isinstance(value, Exception):
            raise value
        return value


def _track(app, title, artist="PNL", duration=230, yt_id="abc"):
    from melos import models
    with app.db() as conn:
        artist_id = models.upsert_artist(conn, artist)
        album_id = models.upsert_album(conn, title, artist_id, None)
        track_id, _ = models.save_track(conn, {
            "title": title, "artist_id": artist_id, "album_id": album_id,
            "duration": duration, "path": f"/tmp/{title}.m4a", "yt_id": yt_id,
            "source": "download",
        })
    return track_id


def test_a_wrong_video_is_reported(app):
    _track(app, "Autre monde", "PNL", 256, "wrong")
    _track(app, "DA", "PNL", 230, "right")
    yt = FakeYT({
        "wrong": {"video_id": "wrong", "title": "Le monde ou rien", "author": "PNL", "duration": 256},
        "right": {"video_id": "right", "title": "DA", "author": "PNL", "duration": 230},
    })
    report = verify.review(app, client=yt)
    assert report["checked"] == 2
    assert [m["track_id"] for m in report["mismatches"]] == [_track_id(app, "Autre monde")]
    assert report["mismatches"][0]["video"]["title"] == "Le monde ou rien"


def _track_id(app, title):
    with app.db() as conn:
        return conn.execute("SELECT id FROM tracks WHERE title = ?", (title,)).fetchone()[0]


def test_a_deleted_video_counts_as_an_error_without_stopping(app):
    _track(app, "DA", "PNL", 230, "gone")
    _track(app, "Naha", "PNL", 286, "ok")
    yt = FakeYT({
        "gone": CatalogUnavailable("introuvable"),
        "ok": {"video_id": "ok", "title": "Naha", "author": "PNL", "duration": 286},
    })
    report = verify.review(app, client=yt)
    assert report["errors"] == 1 and report["checked"] == 1
    assert report["mismatches"] == []


def test_tracks_without_video_id_are_skipped(app):
    _track(app, "Import local", "Anonyme", 200, "")
    yt = FakeYT({})
    assert verify.review(app, client=yt) == {"checked": 0, "errors": 0, "mismatches": []}
    assert yt.calls == []
