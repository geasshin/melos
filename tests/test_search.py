"""HTTP search route + resolve_track, with fake YouTube Music and Deezer clients (no network)."""
from __future__ import annotations

from contextlib import contextmanager
from urllib.parse import quote

import pytest

from conftest import add_track
from melos import dlqueue, scoring, search
from melos.covers import bigger_thumbnail
from melos.models import image_proxy_url
from melos.ytmusic import CatalogUnavailable, YTMusicClient, parse_song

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


def test_catalog_drops_a_reference_that_names_another_song(app, client):
    """Deezer answers « Mélo Décalé » for « Tiakola Mele »: that reference must not rank anything."""
    app.ytm = FakeYT([raw_song(video_id="melo", title="Mélo Décalé", artists=["Tiakola"],
                               artist="Tiakola", album="Mélo Décalé", duration=157)])
    app.deezer = FakeDeezer([{"title": "Mélo Décalé", "artist": "Tiakola",
                              "album": "Mélo Décalé", "duration": 156}])

    status, body = client.get("/api/search/catalog?q=Tiakola%20Mele")

    assert status == 200
    assert body["reference"] is None
    assert not any("durée" in reason for reason in body["best"]["reasons"])
    assert "titre exact" not in body["best"]["reasons"]


def test_catalog_keeps_the_reference_when_it_names_the_query(app, client):
    app.ytm = FakeYT([raw_song(title="Au DD", artists=["PNL"], artist="PNL",
                               album="Au DD", duration=248)])
    app.deezer = FakeDeezer([{"title": "Au DD", "artist": "PNL", "album": "Au DD",
                              "duration": 247}])

    status, body = client.get("/api/search/catalog?q=PNL%20Au%20DD")

    assert status == 200
    assert body["reference"]["duration"] == 247
    assert "durée à 1 s de la référence" in body["best"]["reasons"]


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
    assert body["error"]["message"] == "Le catalogue ne répond pas. Réessaie dans un instant."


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


# ------------------------------------------------------- relevance floor: no shared word, no result

UNRELATED = [
    raw_song(video_id="mariah", title="All I Want for Christmas Is You", artists=["Mariah Carey"],
             artist="Mariah Carey", album="Merry Christmas", duration=241),
    raw_song(video_id="arijit", title="Tum Hi Ho", artists=["Arijit Singh"],
             artist="Arijit Singh", album="Aashiqui 2", duration=261),
    raw_song(video_id="weeknd", title="Blinding Lights", artists=["The Weeknd"],
             artist="The Weeknd", album="After Hours", duration=200),
]


def test_a_query_with_no_shared_word_returns_an_empty_catalogue(app, client):
    """Measured: « zzzqqq » used to show Mariah Carey and Arijit Singh as versions to choose from."""
    app.ytm = FakeYT(UNRELATED)
    app.deezer = FakeDeezer([])

    status, body = client.get("/api/search/catalog?q=zzzqqq")

    assert status == 200
    assert body["candidates"] == []
    assert body["best"] is None
    assert body["needs_choice"] is False


def test_only_the_songs_that_share_a_word_survive(app, client):
    app.ytm = FakeYT(UNRELATED + [raw_song(video_id="lisiere", title="Lisière",
                                           artists=["Hélène Marais"], artist="Hélène Marais",
                                           album="Verre trempé", duration=201)])
    app.deezer = FakeDeezer([])

    status, body = client.get("/api/search/catalog?q=Lisi%C3%A8re")

    assert status == 200
    assert [candidate["video_id"] for candidate in body["candidates"]] == ["lisiere"]


def test_an_album_name_still_finds_its_tracks(app, client):
    """Chercher « Homework » ne nomme ni titre ni artiste : les titres de l'album restent.

    Le plancher lit aussi l'album du candidat, sans quoi une recherche par album, qui marchait,
    revenait vide.
    """
    app.ytm = FakeYT([
        raw_song(video_id="hw1", title="Daftendirekt", artists=["Daft Punk"], artist="Daft Punk",
                 album="Homework", duration=170),
        raw_song(video_id="hw2", title="Around the World", artists=["Daft Punk"], artist="Daft Punk",
                 album="Homework", duration=429),
        raw_song(video_id="other", title="Blinding Lights", artists=["The Weeknd"],
                 artist="The Weeknd", album="After Hours", duration=200),
    ])
    app.deezer = FakeDeezer([])

    status, body = client.get("/api/search/catalog?q=Homework")

    assert status == 200
    assert {candidate["video_id"] for candidate in body["candidates"]} == {"hw1", "hw2"}


def test_an_accented_title_is_found_with_or_without_its_accent(app, client):
    """The floor uses the score's normalize(): « lisiere » and « lisière » are the same word."""
    app.ytm = FakeYT([raw_song(video_id="lisiere", title="Lisière", artists=["Hélène Marais"],
                               artist="Hélène Marais", album="Verre trempé", duration=201)])
    app.deezer = FakeDeezer([])

    for query in ("lisière", "lisiere", "LISIÈRE"):
        status, body = client.get("/api/search/catalog?q=" + quote(query))
        assert status == 200, query
        assert [candidate["title"] for candidate in body["candidates"]] == ["Lisière"], query


def test_an_artist_name_alone_keeps_its_titles(app, client):
    """« brume » names no title but names Brume Électrique: the floor is lexical, not a score threshold.

    Such a candidate scores 34 (artist +7, album +4, official channel +8, base 15), below any
    numeric floor that would drop the 27-point neighbours of « zzzqqq ».
    """
    app.ytm = FakeYT([
        raw_song(video_id="atlas", title="Atlas", artists=["Brume Électrique"],
                 artist="Brume Électrique", album="Atlas", duration=214),
        raw_song(video_id="meridien", title="Méridien", artists=["Brume Électrique"],
                 artist="Brume Électrique", album="Atlas", duration=198),
        raw_song(video_id="mariah", title="All I Want for Christmas Is You", artists=["Mariah Carey"],
                 artist="Mariah Carey", album="Merry Christmas", duration=241),
    ])
    app.deezer = FakeDeezer([])

    status, body = client.get("/api/search/catalog?q=brume")

    assert status == 200
    assert {candidate["title"] for candidate in body["candidates"]} == {"Atlas", "Méridien"}
    assert all(candidate["score"] < scoring.CHOICE_THRESHOLD for candidate in body["candidates"])


def test_a_typo_shares_no_word_so_the_floor_drops_it(app, client):
    """« atllas » does not contain « atlas »: the score gives a typo no lexical point (27, a neighbour).

    Keeping it would need a fuzzy signal inside the score itself; the floor cannot invent one
    without letting near-words such as « brûle » through for « brume ».
    """
    app.ytm = FakeYT([raw_song(video_id="atlas", title="Atlas", artists=["Brume Électrique"],
                               artist="Brume Électrique", album="Atlas", duration=214)])
    app.deezer = FakeDeezer([])

    status, body = client.get("/api/search/catalog?q=atllas")

    assert status == 200
    assert body["candidates"] == []
    assert body["best"] is None


# --------------------------------------------------------------------- artists in the catalogue

class FakeArtistDeezer(FakeDeezer):
    """FakeDeezer + search_artist: the artist shelf of the catalogue search."""

    def __init__(self, artists=None, artist_error=None):
        super().__init__([])
        self.artists = list(artists or [])
        self.artist_error = artist_error
        self.artist_calls: list[tuple[str, int]] = []

    def search_artist(self, name, limit=5):
        self.artist_calls.append((name, limit))
        if self.artist_error:
            raise self.artist_error
        return [dict(a) for a in self.artists][:limit]


def _artist(deezer_id: int, name: str, picture: str | None = None) -> dict:
    return {"id": deezer_id, "name": name, "picture": picture, "nb_fan": 1_000_000 - deezer_id}


def _local_artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name_key = ?", (name,)).fetchone()[0])


def test_catalog_lists_the_artist_the_query_names(app, client, tmp_path):
    add_track(app, tmp_path / "one.m4a", "One More Time", "Daft Punk", "Discovery")
    picture = "https://cdn-images.deezer.com/27.jpg"
    app.ytm = FakeYT([raw_song()])
    app.deezer = FakeArtistDeezer([
        _artist(27, "Daft Punk", picture),
        _artist(99, "Daft Punk Tribute"),      # nom non contenu dans la requête : écarté
        _artist(7, "Autre"),                    # sans rapport : écarté
    ])

    status, body = client.get("/api/search/catalog?q=Daft%20Punk%20One%20More%20Time")

    assert status == 200
    assert body["artists"] == [{"deezer_id": 27, "name": "Daft Punk", "picture": image_proxy_url(picture),
                                "picture_raw": picture,
                                "library_artist_id": _local_artist_id(app, "daft punk")}]


def test_catalog_lists_a_single_shelf_entry_per_artist_name(app, client, tmp_path):
    """Deezer porte parfois deux fiches pour un même nom : une seule pastille dans la recherche."""
    app.ytm = FakeYT([raw_song()])
    app.deezer = FakeArtistDeezer([_artist(27, "PNL"), _artist(28, "Pnl"), _artist(29, "PNL")])

    status, body = client.get("/api/search/catalog?q=PNL")

    assert status == 200
    assert [a["name"] for a in body["artists"]] == ["PNL"]


def test_catalog_artists_match_on_the_deezer_id(app, client, tmp_path):
    add_track(app, tmp_path / "one.m4a", "One More Time", "Les Robots")
    local_id = _local_artist_id(app, "les robots")
    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = 27 WHERE id = ?", (local_id,))
    app.ytm = FakeYT([raw_song()])
    app.deezer = FakeArtistDeezer([_artist(27, "Daft Punk")])

    status, body = client.get("/api/search/catalog?q=daft%20punk")

    assert status == 200
    assert body["artists"][0]["library_artist_id"] == local_id


def test_catalog_keeps_three_artists_at_most(app, client):
    names = ["Daft Punk", "Daft Punk Live", "Daft Punk Tribute", "Daft Punk Cover"]
    app.ytm = FakeYT([raw_song()])
    app.deezer = FakeArtistDeezer([_artist(10 + index, name) for index, name in enumerate(names)])

    status, body = client.get("/api/search/catalog?q=daft%20punk")

    assert status == 200 and [a["name"] for a in body["artists"]] == names[:3]


def test_catalog_artists_survive_a_broken_deezer(app, client):
    app.ytm = FakeYT([raw_song()])
    app.deezer = FakeArtistDeezer(artist_error=RuntimeError("deezer down"))

    status, body = client.get("/api/search/catalog?q=One%20More%20Time")

    assert status == 200 and body["artists"] == []
    assert body["best"]["video_id"] == "vid-1"


def test_cached_catalog_search_keeps_its_artists(app, client, tmp_path):
    fake = FakeArtistDeezer([_artist(27, "Daft Punk")])
    app.ytm = FakeYT([raw_song()])
    app.deezer = fake

    first = client.get("/api/search/catalog?q=daft%20punk")[1]
    assert first["cached"] is False and first["artists"][0]["library_artist_id"] is None

    second = client.get("/api/search/catalog?q=DAFT%20PUNK")[1]
    assert second["cached"] is True and second["artists"] == first["artists"]
    assert len(fake.artist_calls) == 1

    # L'artiste entre dans la base : l'entrée en cache resservit, mais l'id local est recalculé.
    with app.db() as conn:
        artist_id = conn.execute(
            "INSERT INTO artists (name, name_key, created_at) VALUES ('Daft Punk', 'daft punk', ?)",
            ("2026-01-01T00:00:00Z",)).lastrowid
    third = client.get("/api/search/catalog?q=daft%20punk")[1]
    assert third["cached"] is True
    assert third["artists"][0]["library_artist_id"] == int(artist_id)
    assert len(fake.artist_calls) == 1


def test_catalog_calls_deezer_without_an_open_database(app, client):
    active = {"count": 0}
    real_db = app.db

    @contextmanager
    def tracked_db():
        with real_db() as conn:
            active["count"] += 1
            try:
                yield conn
            finally:
                active["count"] -= 1

    class StrictArtistDeezer(FakeArtistDeezer):
        def search_artist(self, name, limit=5):
            assert active["count"] == 0, "a SQLite connection is open during search_artist"
            return super().search_artist(name, limit)

    app.db = tracked_db
    app.ytm = FakeYT([raw_song()])
    app.deezer = StrictArtistDeezer([_artist(27, "Daft Punk")])

    status, body = client.get("/api/search/catalog?q=daft%20punk")

    assert status == 200 and body["artists"][0]["name"] == "Daft Punk"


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
    assert fake_yt.calls == [("Daft Punk One More Time", 20)]
    assert set(result) == {"best", "needs_choice", "absent", "candidates", "verifiable",
                           "reference_duration"}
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


# --------------------------------------------------------------------- ytmusic client


def song_item(video_id: str = "abc", **overrides) -> dict:
    item = {
        "resultType": "song", "title": "One More Time", "videoId": video_id,
        "videoType": "MUSIC_VIDEO_TYPE_ATV", "duration": "2:05",
        "artists": [{"name": "Daft Punk", "id": "1"}],
        "album": {"name": "Discovery", "id": "alb"}, "isExplicit": True, "year": "2001",
        "thumbnails": [
            {"url": "https://yt3.googleusercontent.com/x=w60-h60", "width": 60},
            {"url": "https://yt3.googleusercontent.com/x=w120-h120", "width": 120},
        ],
    }
    item.update(overrides)
    return item


def video_item(video_id: str, title: str, duration: str | None, **overrides) -> dict:
    item = {
        "resultType": "video", "title": title, "videoId": video_id, "duration": duration,
        "videoType": "MUSIC_VIDEO_TYPE_OMV", "artists": [{"name": "PNL"}],
    }
    item.update(overrides)
    return item


class StubCatalogue:
    """Stands in for ytmusicapi.YTMusic: one shelf per filter, plus album tracklists."""

    def __init__(self, free=None, songs=None, albums=None, album_tracks=None):
        self.free = list(free or [])
        self.songs = list(songs or [])
        self.albums = list(albums or [])
        self.album_tracks = dict(album_tracks or {})
        self.calls: list[tuple[str | None, int]] = []
        self.album_calls: list[str] = []

    def search(self, query, filter=None, limit=20):
        self.calls.append((filter, limit))
        if filter == "songs":
            return list(self.songs)
        if filter == "albums":
            return list(self.albums)
        return list(self.free)

    def get_album(self, browse_id):
        self.album_calls.append(browse_id)
        return {"tracks": list(self.album_tracks.get(browse_id, []))}


def client_with(stub) -> YTMusicClient:
    client = YTMusicClient(enabled=True)
    client._client = stub
    return client


def test_ytmusic_parses_songs_and_honours_limit():
    stub = StubCatalogue(free=[song_item(f"v{i}") for i in range(9)],
                         songs=[song_item(f"v{i}") for i in range(9)])
    songs = client_with(stub).search_songs("daft punk", limit=3)

    assert len(songs) == 3
    song = songs[0]
    assert song["video_id"] == "v0" and song["duration"] == 125
    assert song["video_type"] == "ATV"
    assert song["album"] == "Discovery" and song["album_id"] == "alb"
    assert song["artist"] == "Daft Punk" and song["artists"] == ["Daft Punk"]
    assert song["is_explicit"] is True and song["year"] == 2001
    assert song["thumbnail"].endswith("=w544-h544")
    assert (None, 20) in stub.calls and ("songs", 20) in stub.calls


def test_ytmusic_reads_a_video_duration():
    """A video shelf item announces « 4:51 »: the candidate must carry 291 seconds."""
    item = video_item("BtyHYIpykN0", "Au DD", "4:51")
    assert parse_song(item)["duration"] == 291

    stub = StubCatalogue(free=[item], songs=[])
    songs = client_with(stub).search_songs("PNL Au DD", limit=3)
    assert songs[0]["video_id"] == "BtyHYIpykN0" and songs[0]["duration"] == 291
    assert songs[0]["video_type"] == "OMV"


def test_ytmusic_keeps_the_video_the_songs_filter_hides():
    """« PNL Au DD » has no song result at all: the clip must survive the merge."""
    stub = StubCatalogue(free=[video_item("clip", "Au DD", "4:51")],
                         songs=[song_item("simba", title="Simba", duration="4:03")])
    songs = client_with(stub).search_songs("PNL Au DD", limit=5)

    assert [song["video_id"] for song in songs] == ["clip", "simba"]
    assert ("songs", 20) in stub.calls


def test_ytmusic_prefers_the_album_version_of_a_clip():
    """The search only offers the 4:51 clip; the album named by the query holds the 4:08 track."""
    clip = video_item("BtyHYIpykN0", "Au DD", "4:51")
    album = {"resultType": "album", "browseId": "MPREb-audd", "title": "Au DD",
             "artists": [{"name": "PNL", "id": "uc"}]}
    track = {"videoId": "BtyHYIpykN0", "title": "Au DD", "duration": "4:08",
             "duration_seconds": 248, "videoType": "MUSIC_VIDEO_TYPE_OMV",
             "artists": [{"name": "PNL", "id": "uc"}], "album": "Au DD", "trackNumber": 1}
    stub = StubCatalogue(free=[clip, album], songs=[], album_tracks={"MPREb-audd": [track]})

    songs = client_with(stub).search_songs("PNL Au DD", limit=5)

    assert stub.album_calls == ["MPREb-audd"]
    assert len([song for song in songs if song["video_id"] == "BtyHYIpykN0"]) == 1
    assert songs[0]["duration"] == 248 and songs[0]["album"] == "Au DD"


def test_ytmusic_splits_a_video_credit():
    """"JuL - La Bandite // Clip officiel // 2019" is credited to the channel: name the performer."""
    clip = video_item("RMNCkopwr08", "JuL - La Bandite // Clip officiel // 2019", "2:58",
                      videoType="MUSIC_VIDEO_TYPE_UGC", artists=[{"name": "DORETDEPLATINE"}])
    songs = client_with(StubCatalogue(free=[clip], songs=[])).search_songs("Jul La bandite", limit=3)

    assert songs[0]["title"] == "La Bandite"
    assert songs[0]["artist"] == "JuL"
    assert songs[0]["artists"] == ["JuL", "DORETDEPLATINE"]
    assert songs[0]["duration"] == 178


def test_ytmusic_survives_a_failed_shelf():
    class HalfBroken(StubCatalogue):
        def search(self, query, filter=None, limit=20):
            if filter == "songs":
                raise RuntimeError("songs shelf down")
            return super().search(query, filter, limit)

    stub = HalfBroken(free=[video_item("clip", "Au DD", "4:51")])
    songs = client_with(stub).search_songs("PNL Au DD", limit=3)
    assert [song["video_id"] for song in songs] == ["clip"]


def test_ytmusic_raises_when_every_shelf_fails():
    class Broken:
        def search(self, *args, **kwargs):
            raise RuntimeError("catalogue down")

    with pytest.raises(CatalogUnavailable):
        client_with(Broken()).search_songs("PNL Au DD")


def test_ytmusic_disabled_raises():
    with pytest.raises(CatalogUnavailable):
        YTMusicClient(enabled=False).search_songs("x")
