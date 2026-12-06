"""HTTP search route + resolve_track, with fake YouTube Music and Deezer clients (no network)."""
from __future__ import annotations

import pytest

from conftest import add_track
from melos import dlqueue, search
from melos.covers import bigger_thumbnail
from melos.models import image_proxy_url
from melos.ytmusic import CatalogUnavailable

THUMB_RAW = "https://lh3.googleusercontent.com/cover=w544-h544-l90-rj"


def raw_song(**overrides) -> dict:
    data = {
        "video_id": "vid-1",
        "title": "One More Time",
        "artists": ["Daft Punk"],
        "artist": "Daft Punk",
        "album": "Discovery",
        "album_id": "alb-1",
        "duration": 320,
        "video_type": "ATV",
        "thumbnail": THUMB_RAW,
        "is_explicit": False,
        "year": 2001,
    }
    data.update(overrides)
    return data


class FakeYT:
    enabled = True

    def __init__(self, items=None, error=None):
        self.items = list(items or [])
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def search_songs(self, query: str, limit: int = 10) -> list[dict]:
        self.calls.append((query, limit))
        if self.error:
            raise self.error
        return [dict(item) for item in self.items[:limit]]


class FakeDeezer:
    enabled = True

    def __init__(self, hits=None, error=None):
        self.hits = list(hits or [])
        self.error = error

    def search_track(self, query: str, limit: int = 5) -> list[dict]:
        if self.error:
            raise self.error
        return [dict(hit) for hit in self.hits[:limit]]

    def reference_duration(self, title: str, artist=None, isrc=None):
        if self.hits:
            return self.hits[0]["duration"]
        return None


REFERENCE_HIT = {"title": "One More Time", "artist": "Daft Punk", "album": "Discovery",
                 "duration": 320}


def test_catalog_response_shape(app, client):
    app.ytm = FakeYT([raw_song()])
    app.deezer = FakeDeezer([REFERENCE_HIT])

    status, body = client.get("/api/search/catalog?q=Daft%20Punk%20One%20More%20Time")

    assert status == 200
    assert body["query"] == "Daft Punk One More Time"
    assert body["reference"] == {"duration": 320, "title": "One More Time",
                                 "artist": "Daft Punk", "source": "deezer"}
    assert body["best"] == body["candidates"][0]
    required = {"video_id", "title", "artists", "artist", "album", "duration", "video_type",
                "thumbnail", "thumbnail_raw", "is_explicit", "year", "score", "reasons", "flags",
                "in_library", "download"}
    best = body["best"]
    assert required <= set(best)
    assert best["video_id"] == "vid-1" and best["video_type"] == "ATV"
    assert isinstance(best["score"], int) and 0 <= best["score"] <= 100
    assert isinstance(best["reasons"], list) and best["reasons"]
    assert best["flags"] == []
    assert best["thumbnail_raw"] == THUMB_RAW
    assert best["thumbnail"] == image_proxy_url(bigger_thumbnail(THUMB_RAW, 226))  # small proxy for the list
    assert best["in_library"] is None and best["download"] is None
    assert body["needs_choice"] is False


def test_catalog_in_library_and_active_download(app, client, tmp_path):
    track_id = add_track(app, tmp_path / "one.m4a", "One More Time", "Daft Punk", "Discovery",
                         yt_id="vid-1")
    with app.db() as conn:
        download_id = dlqueue.create_download(conn, source="search", video_id="vid-2",
                                              title="Around the World")
    app.ytm = FakeYT([raw_song(), raw_song(video_id="vid-2", title="Around the World",
                                           album="Homework", duration=429)])
    app.deezer = FakeDeezer([REFERENCE_HIT])

    status, body = client.get("/api/search/catalog?q=Daft%20Punk")

    assert status == 200
    by_id = {candidate["video_id"]: candidate for candidate in body["candidates"]}
    assert by_id["vid-1"]["in_library"] == track_id
    assert by_id["vid-2"]["in_library"] is None
    assert by_id["vid-2"]["download"] == {"id": download_id, "status": "queued", "progress": 0.0}


def test_catalog_rejects_short_query(client):
    status, body = client.get("/api/search/catalog?q=a")
    assert status == 422 and body["error"]["code"] == "query_too_short"
    assert body["error"]["message"] == "La recherche doit contenir au moins deux caractères."
    status, body = client.get("/api/search/catalog?q=%20%20")
    assert status == 422 and body["error"]["code"] == "query_too_short"


def test_catalog_unavailable(app, client):
    app.ytm = FakeYT(error=CatalogUnavailable("boom"))
    app.deezer = FakeDeezer([])
    status, body = client.get("/api/search/catalog?q=Daft%20Punk")
    assert status == 503
    assert body["error"]["code"] == "catalog_unavailable"
    assert body["error"]["message"] == "Le catalogue YouTube Music ne répond pas. Réessaie dans un instant."


def test_catalog_limit_is_bounded(app, client):
    fake = FakeYT([raw_song()])
    app.ytm = fake
    app.deezer = FakeDeezer([])

    assert client.get("/api/search/catalog?q=daft&limit=99")[0] == 200
    assert fake.calls[-1] == ("daft", 20)
    assert client.get("/api/search/catalog?q=daft&limit=0")[0] == 200
    assert fake.calls[-1] == ("daft", 1)


def test_catalog_survives_a_broken_deezer(app, client):
    app.ytm = FakeYT([raw_song()])
    app.deezer = FakeDeezer(error=RuntimeError("deezer down"))
    status, body = client.get("/api/search/catalog?q=One%20More%20Time")
    assert status == 200
    assert body["reference"] is None
    assert body["best"]["video_id"] == "vid-1"


def test_resolve_track_prefers_isrc_reference(app):
    class IsrcDeezer:
        enabled = True

        def __init__(self):
            self.received = None

        def reference_duration(self, title, artist=None, isrc=None):
            self.received = (title, artist, isrc)
            return 111.0 if isrc else 222.0

    deezer = IsrcDeezer()
    fake_yt = FakeYT([raw_song(duration=111)])
    app.deezer = deezer
    app.ytm = fake_yt

    result = search.resolve_track(app, "One More Time", "Daft Punk", isrc="GBDUW0000059")

    assert deezer.received == ("One More Time", "Daft Punk", "GBDUW0000059")
    assert fake_yt.calls == [("Daft Punk One More Time", 10)]
    assert set(result) == {"best", "needs_choice", "candidates"}
    assert "durée à 0 s de la référence" in result["best"]["reasons"]
    assert result["best"]["score"] > 80


def test_resolve_track_limits_candidates_to_five(app):
    songs = [raw_song(video_id=f"v{i}", title=f"Song number {i}", duration=200 + i)
             for i in range(8)]
    app.ytm = FakeYT(songs)
    app.deezer = FakeDeezer([])
    result = search.resolve_track(app, "Song", "Artist", duration=200)
    assert len(result["candidates"]) == 5
    assert result["best"] is result["candidates"][0]


def test_resolve_track_propagates_catalog_unavailable(app):
    app.ytm = FakeYT(error=CatalogUnavailable("down"))
    app.deezer = FakeDeezer([])
    with pytest.raises(CatalogUnavailable):
        search.resolve_track(app, "One More Time", "Daft Punk")


def test_ytmusic_parses_songs_and_honours_limit():
    from melos.ytmusic import YTMusicClient

    class Stub:
        def search(self, query, filter=None, limit=20):
            assert filter == "songs"
            return [{
                "title": "One More Time", "videoId": "abc",
                "videoType": "MUSIC_VIDEO_TYPE_ATV", "duration": "2:05",
                "artists": [{"name": "Daft Punk", "id": "1"}],
                "album": {"name": "Discovery", "id": "alb"}, "isExplicit": True, "year": "2001",
                "thumbnails": [
                    {"url": "https://yt3.googleusercontent.com/x=w60-h60", "width": 60},
                    {"url": "https://yt3.googleusercontent.com/x=w120-h120", "width": 120},
                ],
            } for _ in range(9)]

    client = YTMusicClient(enabled=True)
    client._client = Stub()
    songs = client.search_songs("daft punk", limit=3)
    assert len(songs) == 3
    song = songs[0]
    assert song["video_id"] == "abc" and song["duration"] == 125
    assert song["video_type"] == "ATV"
    assert song["album"] == "Discovery" and song["album_id"] == "alb"
    assert song["artist"] == "Daft Punk" and song["artists"] == ["Daft Punk"]
    assert song["is_explicit"] is True and song["year"] == 2001
    assert song["thumbnail"].endswith("=w544-h544")


def test_ytmusic_disabled_raises():
    from melos.ytmusic import YTMusicClient
    with pytest.raises(CatalogUnavailable):
        YTMusicClient(enabled=False).search_songs("x")
