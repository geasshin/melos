"""Deezer client: rate limit, cache TTL, quota retry, failures and normalized shapes (no network)."""
from __future__ import annotations

import json
from urllib.error import URLError

import pytest

from melos.deezer import DeezerClient


class Clock:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


@pytest.fixture
def dz(tmp_path):
    client = DeezerClient(cache_dir=tmp_path / "cache", enabled=True)
    clock = Clock()
    client._clock = clock.now
    client._sleep = clock.sleep
    client._now = lambda: 1000.0 + clock.t
    client.clock = clock
    return client


def seed(client: DeezerClient, payloads: dict):
    """Replace the HTTP call with a canned response table keyed by path."""
    calls = []

    def fake(path, params=None):
        calls.append((path, dict(params or {})))
        if path not in payloads:
            return {"data": []}
        value = payloads[path]
        return value(path, params) if callable(value) else value

    client._get_json = fake
    client.calls = calls
    return calls


def test_search_track_shape(dz):
    seed(dz, {"/search": {"data": [{
        "id": 1, "title": "One More Time", "duration": 320,
        "artist": {"id": 27, "name": "Daft Punk"},
        "album": {"id": 302127, "title": "Discovery", "cover_xl": "https://cdn.example/x.jpg"},
    }]}})
    rows = dz.search_track("daft punk one more time", limit=3)
    assert len(rows) == 1
    track = rows[0]
    assert set(track) == {"id", "title", "artist", "artist_id", "album", "album_id", "duration",
                          "isrc", "track_position", "disk_number", "cover", "release_date"}
    assert track["artist"] == "Daft Punk" and track["artist_id"] == 27
    assert track["album"] == "Discovery" and track["album_id"] == 302127
    assert track["duration"] == 320 and track["cover"] == "https://cdn.example/x.jpg"
    assert track["isrc"] is None
    assert dz.calls[-1] == ("/search", {"q": "daft punk one more time", "limit": 3})


def test_artist_and_album_shapes(dz):
    album_payload = {
        "id": 302127, "title": "Discovery", "release_date": "2001-03-07",
        "record_type": "album", "cover_xl": "https://cdn.example/big.jpg", "nb_tracks": 14,
        "artist": {"id": 27, "name": "Daft Punk"},
        "tracks": {"data": [{"id": 5, "title": "One More Time", "duration": 320,
                             "artist": {"id": 27, "name": "Daft Punk"}, "track_position": 1,
                             "disk_number": 1, "isrc": "GBDUW0000059"}]},
    }
    seed(dz, {
        "/artist/27": {"id": 27, "name": "Daft Punk", "picture_xl": "https://cdn.example/p.jpg",
                       "nb_fan": 1000},
        "/artist/27/albums": {"data": [
            {"id": 1, "title": "Homework", "release_date": "1997-01-20", "record_type": "album",
             "cover_xl": "https://cdn.example/h.jpg", "nb_tracks": 16},
            {"id": 2, "title": "Discovery", "release_date": "2001-03-07", "record_type": "album",
             "cover_xl": "https://cdn.example/d.jpg", "nb_tracks": 14},
        ], "total": 2},
        "/album/302127": album_payload,
    })
    artist = dz.artist(27)
    assert artist["name"] == "Daft Punk" and artist["picture"] == "https://cdn.example/p.jpg"
    assert set(artist) == {"id", "name", "picture", "nb_fan"}

    albums = dz.artist_albums(27, limit=10)
    assert [album["title"] for album in albums] == ["Discovery", "Homework"]
    # `contributors` (schéma 20, C-49) : les artistes principaux, vide sur une liste d'albums.
    assert set(albums[0]) == {"id", "title", "artist", "artist_id", "contributors", "release_date",
                              "record_type", "cover", "nb_tracks"}
    assert albums[0]["contributors"] == []

    album = dz.album(302127)
    assert album["title"] == "Discovery" and len(album["tracks"]) == 1
    track = album["tracks"][0]
    assert track["album"] == "Discovery" and track["album_id"] == 302127
    assert track["isrc"] == "GBDUW0000059" and track["track_position"] == 1


def _album_row(track_id, title, position=None, disc=None):
    row = {"id": track_id, "title": title, "duration": 200}
    if position is not None:
        row["track_position"] = position
    if disc is not None:
        row["disk_number"] = disc
    return row


def test_album_tracks_come_out_in_tracklist_order(dz):
    """The API sometimes lists the tracks out of order: disc then position decides."""
    seed(dz, {"/album/7": {"id": 7, "title": "Double disque", "tracks": {"data": [
        _album_row(16, "Épilogue", 2, 2),
        _album_row(13, "Troisième", 3, 1),
        _album_row(15, "Rappel", 1, 2),
        _album_row(11, "Première", 1, 1),
        _album_row(14, "Quatrième", 4, 1),
        _album_row(12, "Deuxième", 2, 1),
    ]}}})

    album = dz.album(7)
    assert [t["title"] for t in album["tracks"]] == [
        "Première", "Deuxième", "Troisième", "Quatrième", "Rappel", "Épilogue"]
    assert [(t["disk_number"], t["track_position"]) for t in album["tracks"]] == [
        (1, 1), (1, 2), (1, 3), (1, 4), (2, 1), (2, 2)]
    assert [t["id"] for t in dz.album_tracks(7)] == [11, 12, 13, 14, 15, 16]


def test_album_without_positions_keeps_the_order_deezer_sends(dz):
    """Mesuré le 6 décembre sur « Le monde Chico » : /album/{id} rend ses 17 pistes dans l'ordre de
    l'album, sans `track_position` ni `disk_number`. Ce test exigeait avant un tri alphabétique,
    qui mélangeait toute tracklist réelle : l'ordre reçu fait foi, et il numérote les pistes."""
    seed(dz, {"/album/8": {"id": 8, "title": "Sans pistes", "tracks": {"data": [
        _album_row(21, "Zéphyr"),
        _album_row(20, "Aube"),
        "junk",
        _album_row(22, "Été"),
    ]}}})

    tracks = dz.album(8)["tracks"]
    assert [t["title"] for t in tracks] == ["Zéphyr", "Aube", "Été"]
    assert [(t["disk_number"], t["track_position"]) for t in tracks] == [(1, 1), (1, 2), (1, 3)]
    assert [t["id"] for t in dz.album_tracks(8)] == [21, 20, 22]


def test_artist_top_tracks_shape_and_limit(dz):
    seed(dz, {"/artist/27/top": {"data": [
        {"id": 1, "title": "One More Time", "duration": 320,
         "artist": {"id": 27, "name": "Daft Punk"},
         "album": {"id": 302127, "title": "Discovery", "cover_xl": "https://cdn.example/d.jpg"}},
        {"id": 2, "title": "Get Lucky", "duration": 369, "artist": {"id": 27, "name": "Daft Punk"}},
    ]}})

    rows = dz.top_tracks(27, limit=10)

    assert [row["title"] for row in rows] == ["One More Time", "Get Lucky"]
    assert set(rows[0]) == {"id", "title", "artist", "artist_id", "album", "album_id", "duration",
                            "isrc", "track_position", "disk_number", "cover", "release_date"}
    assert rows[0]["artist"] == "Daft Punk" and rows[0]["album"] == "Discovery"
    assert rows[0]["cover"] == "https://cdn.example/d.jpg"
    assert dz.calls[-1] == ("/artist/27/top", {"limit": 10})
    assert [row["id"] for row in dz.top_tracks(27, limit=1)] == [1]


def test_artist_top_tracks_failure_returns_empty(dz):
    dz._get_json = lambda path, params=None: {"error": {"type": "DataException",
                                                        "message": "no data", "code": 800}}
    assert dz.top_tracks(27) == []


def test_rate_limit_stops_at_fifty_per_window(dz):
    calls = []

    def fake(path, params=None):
        calls.append(dz._clock())
        return {"data": []}

    dz._get_json = fake
    for i in range(60):
        dz.search_track(f"query {i}", limit=1)

    assert len(calls) == 60
    assert len([t for t in calls if t < calls[0] + 5.0]) <= 50
    assert calls[50] - calls[0] >= 5.0
    assert dz.clock.sleeps and dz.clock.sleeps[0] >= 5.0


def test_cache_ttl(dz):
    calls = seed(dz, {"/search": {"data": [{"id": 1, "title": "X", "duration": 100}]}})
    assert len(dz.search_track("x")) == 1
    assert len(dz.search_track("x")) == 1
    assert len(calls) == 1                       # memory hit

    dz.clock.t = 3601.0                          # past the one-hour search TTL
    dz.search_track("x")
    assert len(calls) == 2


def test_cache_survives_a_restart(tmp_path):
    first = DeezerClient(cache_dir=tmp_path / "cache", enabled=True)
    first._now = lambda: 1000.0
    seed(first, {"/search": {"data": [{"id": 1, "title": "X", "duration": 100}]}})
    assert first.search_track("x")

    second = DeezerClient(cache_dir=tmp_path / "cache", enabled=True)
    second._now = lambda: 1000.0
    second._get_json = lambda path, params=None: (_ for _ in ()).throw(AssertionError("network"))
    assert [row["title"] for row in second.search_track("x")] == ["X"]


def test_quota_error_is_retried_once(dz):
    responses = [
        {"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}},
        {"data": [{"id": 1, "title": "X", "duration": 100, "artist": {"id": 2, "name": "Y"}}]},
    ]

    def fake(path, params=None):
        return responses.pop(0)

    dz._get_json = fake
    rows = dz.search_track("x")
    assert [row["title"] for row in rows] == ["X"]
    assert responses == []
    assert 5.0 in dz.clock.sleeps


def test_other_errors_return_empty(dz):
    dz._get_json = lambda path, params=None: {"error": {"type": "DataException",
                                                        "message": "no data", "code": 800}}
    assert dz.search_track("x") == []
    assert dz.track_by_isrc("ABC") is None


def test_network_failure_never_raises(dz):
    def boom(path, params=None):
        raise URLError("down")

    dz._get_json = boom
    assert dz.search_track("x") == []
    assert dz.track_by_isrc("GBDUW0000059") is None
    assert dz.artist_albums(27) == []
    assert dz.album(302127) is None


def test_disabled_client_does_no_io(tmp_path):
    client = DeezerClient(cache_dir=tmp_path / "cache", enabled=False)
    client._get_json = lambda path, params=None: (_ for _ in ()).throw(AssertionError("network"))
    assert client.search_track("x") == []
    assert client.search_artist("x") == []
    assert client.track_by_isrc("ABC") is None
    assert client.artist(1) is None
    assert client.artist_albums(1) == []
    assert client.top_tracks(1) == []
    assert client.album(1) is None
    assert client.related_artists(1) == []
    assert client.reference_duration("Title", "Artist") is None


def test_reference_duration_prefers_isrc(dz):
    seed(dz, {
        "/track/isrc:GBDUW0000059": {"id": 9, "title": "One More Time", "duration": 111,
                                     "isrc": "GBDUW0000059",
                                     "artist": {"id": 27, "name": "Daft Punk"},
                                     "album": {"id": 1, "title": "Discovery"}},
        "/search": {"data": [{"id": 1, "title": "One More Time", "duration": 222,
                              "artist": {"id": 27, "name": "Daft Punk"}}]},
    })
    assert dz.reference_duration("One More Time", "Daft Punk", isrc="gbduw0000059") == 111.0
    assert dz.calls[0][0] == "/track/isrc:GBDUW0000059"


def test_reference_duration_needs_an_artist_match(dz):
    seed(dz, {"/search": {"data": [{"id": 1, "title": "One More Time", "duration": 222,
                                    "artist": {"id": 2, "name": "Someone Else"}}]}})
    assert dz.reference_duration("One More Time", "Daft Punk") is None
    assert dz.reference_duration("One More Time") == 222.0


def test_cached_file_is_json(tmp_path):
    client = DeezerClient(cache_dir=tmp_path / "cache", enabled=True)
    client._now = lambda: 1000.0
    seed(client, {"/search": {"data": []}})
    client.search_track("x")
    files = list((tmp_path / "cache").glob("*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text())
    assert data["expires_at"] > 1000.0 and data["payload"] == {"data": []}


# ---------------------------------------------------------------- discographie paginée (A8)

def _disc_album(album_id: int, title: str, date: str) -> dict:
    return {"id": album_id, "title": title, "release_date": date, "record_type": "album",
            "nb_tracks": 10, "artist": {"id": 27, "name": "Daft Punk"}}


def test_artist_albums_reads_every_page(dz):
    """La forme réelle : les albums dans `data`, le lien de la page suivante dans `next`."""
    pages = {
        0: {"data": [_disc_album(3, "Troisième", "2023-01-01"), _disc_album(2, "Deuxième", "2022-01-01")],
            "total": 3, "next": "https://api.deezer.com/artist/27/albums?limit=2&index=2"},
        2: {"data": [_disc_album(1, "Premier", "2021-01-01")], "total": 3},
    }
    calls = []

    def fake(path, params=None):
        params = dict(params or {})
        calls.append((path, params))
        return pages[params.get("index", 0)]

    dz._get_json = fake

    albums = dz.artist_albums(27, limit=2)

    assert [album["title"] for album in albums] == ["Troisième", "Deuxième", "Premier"]
    assert calls == [("/artist/27/albums", {"limit": 2}),
                     ("/artist/27/albums", {"limit": 2, "index": 2})]


def test_artist_albums_stops_at_the_safety_ceiling(dz):
    """Un catalogue sans fin ne fait pas boucler la lecture : le plafond arrête la marche."""
    def fake(path, params=None):
        index = int((params or {}).get("index", 0))
        return {"data": [_disc_album(index + 1, f"Album {index + 1}", "2020-01-01")], "total": 9999,
                "next": f"https://api.deezer.com/artist/27/albums?limit=1&index={index + 1}"}

    dz._get_json = fake

    albums = dz.artist_albums(27, limit=1, max_albums=3)

    assert [album["id"] for album in albums] == [1, 2, 3]


def test_artist_albums_stops_the_walk_after_the_page_ceiling(dz, monkeypatch):
    import melos.deezer as deezer_module
    monkeypatch.setattr(deezer_module, "ALBUMS_MAX_PAGES", 2)

    def fake(path, params=None):
        index = int((params or {}).get("index", 0))
        return {"data": [_disc_album(index + 1, f"Album {index + 1}", "2020-01-01")], "total": 9999,
                "next": f"https://api.deezer.com/artist/27/albums?limit=1&index={index + 1}"}

    dz._get_json = fake

    albums = dz.artist_albums(27, limit=1)

    assert [album["id"] for album in albums] == [1, 2]
