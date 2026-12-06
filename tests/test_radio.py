"""Radio: seed excluded, exclusions honoured, Deezer fallback, determinism, routes."""
from __future__ import annotations

import itertools
from contextlib import contextmanager

import pytest

from conftest import add_track
from melos import radio
from melos.http import HttpError
from melos.models import name_key

_COUNTER = itertools.count()


def _add(app, tmp_path, artist: str, title: str) -> int:
    path = tmp_path / f"{name_key(artist).replace(' ', '-')}-{next(_COUNTER)}.m4a"
    return add_track(app, path, title, artist)


def _library(app, tmp_path, counts: dict[str, int]) -> dict[str, list[int]]:
    return {artist: [_add(app, tmp_path, artist, f"{artist} morceau {i}") for i in range(count)]
            for artist, count in counts.items()}


def _set_deezer_id(app, artist: str, deezer_id: int) -> None:
    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = ? WHERE name = ?", (deezer_id, artist))


class FakeDeezer:
    """Duck-typed DeezerClient: neighbours by ids, no network at all."""

    def __init__(self, mapping: dict[int, list[str]] | None = None, enabled: bool = True,
                 search: dict[str, int] | None = None, broken: bool = False):
        self.mapping = mapping or {}
        self.search_map = search or {}
        self.enabled = enabled
        self.broken = broken
        self.calls: list[int] = []
        self.searches: list[str] = []

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls.append(int(deezer_id))
        if self.broken:
            raise RuntimeError("deezer is down")
        names = self.mapping.get(int(deezer_id), [])
        return [{"id": 8000 + i, "name": name, "picture": None, "nb_fan": 1}
                for i, name in enumerate(names)][:limit]

    def search_artist(self, name: str, limit: int = 5) -> list[dict]:
        self.searches.append(name)
        found = self.search_map.get(name)
        return [{"id": found, "name": name, "picture": None, "nb_fan": 1}] if found else []


# ---------------------------------------------------------------- selection

def test_radio_starts_from_a_seed_and_leaves_it_out(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 6, "Bravo": 6, "Charlie": 6, "Delta": 6})
    _set_deezer_id(app, "Alpha", 100)
    app.deezer = FakeDeezer({100: ["Bravo", "Charlie"]})

    seed = lib["Alpha"][0]
    body = radio.tracks_for(app, seed, limit=12)
    ids = [t["id"] for t in body["tracks"]]

    assert body["seed"]["id"] == seed and body["seed"]["title"] == "Alpha morceau 0"
    assert seed not in ids
    assert len(ids) == 12 and len(set(ids)) == 12
    assert body["source"] == "deezer"
    artists = {t["artist"] for t in body["tracks"]}
    assert {"Bravo", "Charlie"} <= artists
    assert app.deezer.calls == [100]


def test_excluded_tracks_never_appear(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 6, "Bravo": 8})
    seed = lib["Alpha"][0]
    excluded = lib["Alpha"][1:] + lib["Bravo"][:3]

    body = radio.tracks_for(app, seed, limit=4, exclude=excluded)
    ids = [t["id"] for t in body["tracks"]]
    assert seed not in ids and not set(ids) & set(excluded)
    assert len(ids) == len(set(ids)) == 4

    # The exclude order must not change the radio of the day.
    other = radio.tracks_for(app, seed, limit=4, exclude=list(reversed(excluded)))
    assert [t["id"] for t in other["tracks"]] == ids


def test_deezer_down_falls_back_to_the_library(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 5, "Bravo": 5, "Charlie": 5})
    _set_deezer_id(app, "Alpha", 100)
    app.deezer = FakeDeezer({100: ["Bravo"]}, broken=True)

    body = radio.tracks_for(app, lib["Alpha"][0], limit=10)
    assert body["source"] == "library"
    assert len(body["tracks"]) == 10
    assert app.deezer.calls == [100]


def test_deezer_without_a_local_neighbour_falls_back_to_the_library(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 5, "Bravo": 5})
    _set_deezer_id(app, "Alpha", 100)
    app.deezer = FakeDeezer({100: ["Inconnu A", "Inconnu B"]})

    body = radio.tracks_for(app, lib["Alpha"][0], limit=6)
    assert body["source"] == "library"
    assert {t["artist"] for t in body["tracks"]} <= {"Alpha", "Bravo"}


def test_deezer_off_is_never_asked(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 5, "Bravo": 5})
    _set_deezer_id(app, "Alpha", 100)
    fake = FakeDeezer({100: ["Bravo"]}, enabled=False)
    app.deezer = fake

    body = radio.tracks_for(app, lib["Alpha"][0], limit=5)
    assert fake.calls == [] and fake.searches == []
    assert body["source"] == "library"
    assert len(body["tracks"]) == 5


def test_artist_without_deezer_id_is_resolved_by_name(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 4, "Bravo": 4})
    fake = FakeDeezer({555: ["Bravo"]}, search={"Alpha": 555})
    app.deezer = fake

    body = radio.tracks_for(app, lib["Alpha"][0], limit=4)
    assert fake.searches == ["Alpha"] and fake.calls == [555]
    assert body["source"] == "deezer"


def test_deezer_is_called_without_an_open_database(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 4, "Bravo": 4})
    _set_deezer_id(app, "Alpha", 100)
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

    class StrictFake(FakeDeezer):
        def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
            assert active["count"] == 0, "a SQLite connection is open during the Deezer call"
            return super().related_artists(deezer_id, limit)

    app.db = tracked_db
    app.deezer = StrictFake({100: ["Bravo"]})

    body = radio.tracks_for(app, lib["Alpha"][0], limit=4)
    assert body["source"] == "deezer" and len(body["tracks"]) == 4


def test_the_most_played_artist_comes_first_without_deezer(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 5, "Bravo": 5, "Charlie": 5})
    with app.db() as conn:
        conn.execute("UPDATE tracks SET play_count = 9 WHERE artist_id = ?",
                     (conn.execute("SELECT id FROM artists WHERE name = 'Charlie'").fetchone()[0],))

    body = radio.tracks_for(app, lib["Alpha"][0], limit=3, exclude=lib["Alpha"])
    # Alpha owns the seed and is excluded from the pool; Charlie is the most played of the rest.
    assert body["tracks"][0]["artist"] == "Charlie"


# ---------------------------------------------------------------- determinism

def test_radio_is_deterministic_within_a_day(app, tmp_path, monkeypatch):
    lib = _library(app, tmp_path, {"Alpha": 6, "Bravo": 6, "Charlie": 6, "Delta": 6})
    _set_deezer_id(app, "Alpha", 100)
    app.deezer = FakeDeezer({100: ["Bravo", "Charlie"]})
    seed = lib["Alpha"][0]

    monkeypatch.setattr(radio, "local_day", lambda: "2026-12-06")
    first = [t["id"] for t in radio.tracks_for(app, seed, limit=15)["tracks"]]
    second = [t["id"] for t in radio.tracks_for(app, seed, limit=15)["tracks"]]
    assert first == second
    # A longer limit extends the same order instead of reshuffling it.
    longer = [t["id"] for t in radio.tracks_for(app, seed, limit=20)["tracks"]]
    assert longer[:len(first)] == first

    orders = set()
    for day in ("2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09"):
        monkeypatch.setattr(radio, "local_day", lambda day=day: day)
        orders.add(tuple(t["id"] for t in radio.tracks_for(app, seed, limit=15)["tracks"]))
    assert len(orders) > 1


# ---------------------------------------------------------------- empty and errors

def test_empty_library_yields_an_empty_radio_without_error(app, client):
    assert radio.tracks_for(app, 1) == {"seed": None, "tracks": [], "source": "library"}

    status, body = client.get("/api/radio?track_id=1")
    assert status == 200
    assert body == {"seed": None, "tracks": [], "source": "library"}


def test_unknown_seed_is_a_404_in_a_non_empty_library(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 3, "Bravo": 3})
    with pytest.raises(HttpError) as caught:
        radio.tracks_for(app, 999999)
    assert caught.value.status == 404 and caught.value.code == "track_not_found"


# ---------------------------------------------------------------- route

def test_radio_route_returns_the_seed_tracks_and_source(app, client, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 5, "Bravo": 5, "Charlie": 5})
    _set_deezer_id(app, "Alpha", 100)
    app.deezer = FakeDeezer({100: ["Bravo", "Charlie"]})
    seed = lib["Alpha"][0]

    status, body = client.get(
        f"/api/radio?track_id={seed}&limit=8&exclude={lib['Alpha'][1]},{lib['Alpha'][2]},n'importe")
    assert status == 200
    assert set(body) == {"seed", "tracks", "source"}
    assert body["seed"]["id"] == seed and body["source"] == "deezer"
    ids = [t["id"] for t in body["tracks"]]
    assert len(ids) == 8 and len(set(ids)) == 8
    assert seed not in ids and lib["Alpha"][1] not in ids
    track = body["tracks"][0]
    assert {"id", "title", "artist", "duration", "cover", "stream", "deletable"} <= set(track)
    assert track["stream"] == f"/api/stream/{track['id']}"


def test_radio_route_checks_its_parameters(app, client, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 3, "Bravo": 3})

    status, body = client.get("/api/radio")
    assert status == 400 and body["error"]["code"] == "track_id_missing"

    status, body = client.get("/api/radio?track_id=abc")
    assert status == 400 and body["error"]["code"] == "bad_request"

    status, body = client.get("/api/radio?track_id=999999")
    assert status == 404 and body["error"]["code"] == "track_not_found"
    assert "introuvable" in body["error"]["message"]

    status, body = client.get(f"/api/radio?track_id={lib['Alpha'][0]}&limit=2")
    assert status == 200 and len(body["tracks"]) == 2
