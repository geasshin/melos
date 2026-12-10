"""Catalogue search cache: one network call per identical query, TTL, bound, invalidation.

Every test uses fake YouTube Music and Deezer clients: nothing leaves the process.
"""
from __future__ import annotations

from conftest import add_track
from melos import search
from melos.search_cache import MAX_ENTRIES, TTL_SECONDS, SearchCache, make_key
from melos.ytmusic import CatalogUnavailable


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
        "thumbnail": "https://lh3.googleusercontent.com/cover=w544-h544-l90-rj",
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
        self.calls = 0

    def search_track(self, query: str, limit: int = 5) -> list[dict]:
        self.calls += 1
        if self.error:
            raise self.error
        return [dict(hit) for hit in self.hits[:limit]]


class Clock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_two_identical_searches_use_one_network_call(app, client):
    fake = FakeYT([raw_song()])
    deezer = FakeDeezer([])
    app.ytm, app.deezer = fake, deezer

    status, first = client.get("/api/search/catalog?q=Daft%20Punk")
    status2, second = client.get("/api/search/catalog?q=Daft%20Punk")

    assert status == 200 and status2 == 200
    assert first["cached"] is False
    assert second["cached"] is True
    assert fake.calls == [("Daft Punk", 10)]
    assert deezer.calls == 1
    assert second["candidates"] == first["candidates"]
    assert search.cache_stats(app) == {"size": 1, "hits": 1, "misses": 1}


def test_key_ignores_case_and_extra_spaces(app, client):
    fake = FakeYT([raw_song()])
    app.ytm, app.deezer = fake, FakeDeezer([])

    client.get("/api/search/catalog?q=Daft%20Punk")
    status, second = client.get("/api/search/catalog?q=%20%20DAFT%20%20%20punk%20")

    assert status == 200 and second["cached"] is True
    assert fake.calls == [("Daft Punk", 10)]
    assert second["query"] == "DAFT   punk"  # typed shape kept, identity normalized
    assert search.cache_stats(app)["hits"] == 1


def test_a_different_limit_does_not_reuse_the_entry(app, client):
    """The response is sized by `limit`: serving ten candidates for a one-candidate ask would
    change the shape, so the limit belongs to the cache key."""
    fake = FakeYT([raw_song(video_id=f"v{i}", title=f"Song {i}") for i in range(6)])
    app.ytm, app.deezer = fake, FakeDeezer([])

    _, full = client.get("/api/search/catalog?q=Daft&limit=10")
    status, short = client.get("/api/search/catalog?q=Daft&limit=2")

    assert full["cached"] is False and short["cached"] is False
    assert len(short["candidates"]) == 2
    assert fake.calls == [("Daft", 10), ("Daft", 2)]


def test_entry_expires_after_ten_minutes(app, client):
    clock = Clock()
    app._search_cache = SearchCache(clock=clock)
    fake = FakeYT([raw_song()])
    app.ytm, app.deezer = fake, FakeDeezer([])

    client.get("/api/search/catalog?q=Daft")
    clock.now += TTL_SECONDS - 1
    _, fresh = client.get("/api/search/catalog?q=Daft")
    clock.now += 2
    _, expired = client.get("/api/search/catalog?q=Daft")

    assert fresh["cached"] is True
    assert expired["cached"] is False
    assert len(fake.calls) == 2
    assert search.cache_stats(app) == {"size": 1, "hits": 1, "misses": 2}


def test_network_error_is_not_cached(app, client):
    fake = FakeYT(error=CatalogUnavailable("boom"))
    app.ytm, app.deezer = fake, FakeDeezer([])

    status, body = client.get("/api/search/catalog?q=Daft")
    assert status == 503 and body["error"]["code"] == "catalog_unavailable"
    assert search.cache_stats(app)["size"] == 0

    fake.error = None
    fake.items = [raw_song()]
    status, body = client.get("/api/search/catalog?q=Daft")
    assert status == 200 and body["cached"] is False
    assert search.cache_stats(app) == {"size": 1, "hits": 0, "misses": 2}


def test_an_empty_answer_is_not_cached(app, client):
    """An outage can look like 'no result': an empty answer never enters the cache."""
    fake = FakeYT([])
    app.ytm, app.deezer = fake, FakeDeezer([])

    _, first = client.get("/api/search/catalog?q=Daft")
    assert first["candidates"] == [] and first["cached"] is False
    fake.items = [raw_song()]
    _, second = client.get("/api/search/catalog?q=Daft")

    assert second["candidates"] and second["cached"] is False
    assert len(fake.calls) == 2


def test_a_library_change_drops_stale_local_ids(app, client, tmp_path):
    fake = FakeYT([raw_song()])
    app.ytm, app.deezer = fake, FakeDeezer([])

    _, first = client.get("/api/search/catalog?q=Daft%20Punk")
    assert first["best"]["in_library"] is None
    track_id = add_track(app, tmp_path / "one.m4a", "One More Time", "Daft Punk", yt_id="vid-1")

    status, second = client.get("/api/search/catalog?q=Daft%20Punk")

    assert status == 200
    assert second["cached"] is False
    assert second["best"]["in_library"] == track_id
    assert len(fake.calls) == 2


def test_explicit_invalidation_empties_the_cache(app, client):
    fake = FakeYT([raw_song()])
    app.ytm, app.deezer = fake, FakeDeezer([])

    client.get("/api/search/catalog?q=Daft")
    client.get("/api/search/catalog?q=One%20More%20Time")   # deux requêtes que le plancher garde
    assert search.cache_stats(app)["size"] == 2

    search.invalidate_cache(app)

    assert search.cache_stats(app) == {"size": 0, "hits": 0, "misses": 2}
    _, again = client.get("/api/search/catalog?q=Daft")
    assert again["cached"] is False
    assert len(fake.calls) == 3


def test_country_partitions_the_key(app, client):
    fake = FakeYT([raw_song()])
    app.ytm, app.deezer = fake, FakeDeezer([])
    app.search_country = "FR"

    client.get("/api/search/catalog?q=Daft")
    _, france = client.get("/api/search/catalog?q=Daft")
    app.search_country = "BE"
    _, belgium = client.get("/api/search/catalog?q=Daft")

    assert france["cached"] is True
    assert belgium["cached"] is False
    assert len(fake.calls) == 2


def test_make_key_normalizes_query_and_keeps_country():
    assert make_key("  Daft   Punk ", 10) == make_key("daft punk", 10)
    assert make_key("Daft", 10) != make_key("Daft", 10, "FR")
    assert make_key("Daft", 10, " FR ") != make_key("Daft", 10, "BE")
    assert make_key("Daft", 10) != make_key("Daft", 5)


def test_cache_is_bounded_to_five_hundred_entries():
    cache = SearchCache()
    for index in range(MAX_ENTRIES + 1):
        cache.put(("fr", f"query {index}", 10), {"index": index})

    assert MAX_ENTRIES == 500
    assert cache.stats()["size"] == MAX_ENTRIES
    assert cache.get(("fr", "query 0", 10)) is None  # the oldest was evicted first
    assert cache.get(("fr", f"query {MAX_ENTRIES}", 10)) == {"index": MAX_ENTRIES}


def test_ttl_and_stats_on_the_cache_itself():
    clock = Clock()
    cache = SearchCache(clock=clock)
    cache.put(("", "daft", 10), {"value": 1})

    clock.now += TTL_SECONDS - 0.5
    assert cache.get(("", "daft", 10)) == {"value": 1}
    clock.now += 0.5
    assert cache.get(("", "daft", 10)) is None
    assert cache.stats() == {"size": 0, "hits": 1, "misses": 1}


def test_cached_response_keeps_the_client_shape(app, client):
    fake = FakeYT([raw_song()])
    app.ytm, app.deezer = fake, FakeDeezer([])

    _, first = client.get("/api/search/catalog?q=Daft%20Punk")
    _, second = client.get("/api/search/catalog?q=Daft%20Punk")

    expected = {"query", "reference", "best", "needs_choice", "candidates", "artists", "cached"}
    assert set(first) == expected and set(second) == expected
    assert first["artists"] == [] and second["artists"] == []
    required = {"video_id", "title", "artists", "artist", "album", "duration", "video_type",
                "thumbnail", "thumbnail_raw", "is_explicit", "year", "score", "reasons", "flags",
                "in_library", "download"}
    assert required <= set(second["candidates"][0])
    assert second["best"] == second["candidates"][0]
    assert second["reference"] == first["reference"]
