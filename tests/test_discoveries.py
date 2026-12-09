"""Découvertes de la semaine : sélection du catalogue, exclusions, déterminisme et stockage."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime

from conftest import add_track
from melos import db, discoveries, scheduler
from melos.deezer import DeezerClient
from melos.models import name_key

WEEK = "2026-W49"
PREVIOUS = "2026-W48"


class CatalogFake:
    """Un client Deezer de test : artistes liés, titres populaires et une fiche d'album."""

    def __init__(self, related=None, top=None, album=None):
        self.related = related or {}
        self.top = top or {}
        self.album_data = album
        self.calls: list[tuple[str, int]] = []

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls.append(("related", int(deezer_id)))
        return [dict(a) for a in self.related.get(int(deezer_id), [])][:limit]

    def top_tracks(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls.append(("top", int(deezer_id)))
        return [dict(t) for t in self.top.get(int(deezer_id), [])][:limit]

    def album(self, album_id: int) -> dict | None:
        return self.album_data


def artist(deezer_id: int, name: str) -> dict:
    return DeezerClient._artist({"id": deezer_id, "name": name, "nb_fan": 10,
                                 "picture_big": "https://cdn.example/a.jpg"})


def track(deezer_id: int, title: str, artist_id: int, artist_name: str,
          isrc: str | None = None, album: str = "Un album") -> dict:
    return DeezerClient._track({
        "id": deezer_id, "title": title, "duration": 200, "isrc": isrc,
        "artist": {"id": artist_id, "name": artist_name},
        "album": {"id": 7000 + deezer_id, "title": album,
                  "cover_big": "https://cdn.example/c.jpg", "release_date": "2026-01-01"},
    })


def library(app, tmp_path, artists: dict[str, int]) -> dict[str, int]:
    """Une bibliothèque d'un titre par artiste, avec l'identifiant catalogue de chacun."""
    ids = {}
    for name, deezer_id in artists.items():
        ids[name] = add_track(app, tmp_path / f"{name_key(name)}.m4a", f"Titre {name}", name)
        with app.db() as conn:
            conn.execute("UPDATE artists SET deezer_id = ? WHERE name = ?", (deezer_id, name))
    return ids


# ---------------------------------------------------------------- selection

def test_discoveries_skip_library_artists_and_library_tracks(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100, "Delta": 400})
    app.config.network = True
    add_track(app, tmp_path / "deja.m4a", "Deja", "Alpha")
    add_track(app, tmp_path / "commun.m4a", "Commun", "Alpha", isrc="FR001")
    fake = CatalogFake(
        related={100: [artist(400, "Delta"), artist(500, "Echo")]},
        top={500: [track(1, "Commun", 100, "Alpha", isrc="FR001"),
                   track(2, "Deja", 100, "Alpha"),
                   track(3, "Nouveau", 500, "Echo"),
                   track(4, "Encore", 500, "Echo")]},
    )
    app.deezer = fake

    items = discoveries.build(app, WEEK)
    titles = [item["title"] for item in items]
    assert "Nouveau" in titles and "Encore" in titles
    assert "Commun" not in titles, "un ISRC déjà en bibliothèque écarte le titre"
    assert "Deja" not in titles, "un titre et un artiste déjà en bibliothèque écartent le titre"
    assert all(item["artist"] != "Delta" for item in items), "un artiste en bibliothèque est écarté"
    # Depuis la règle du 9 décembre 2026 (soir), les artistes d'affinité sont une source : Delta,
    # artiste de la bibliothèque et d'affinité, est désormais demandé. L'exclusion ne vise plus que
    # les artistes liés qui seraient déjà en bibliothèque (voir test_discovery_rules).


def test_discoveries_skip_last_week_selection(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    app.config.network = True
    fake = CatalogFake(
        related={100: [artist(500, "Echo")]},
        top={500: [track(1, "Nouveau", 500, "Echo"), track(2, "Encore", 500, "Echo")]},
    )
    app.deezer = fake
    with app.db() as conn:
        db.set_setting(conn, "discoveries:" + PREVIOUS,
                       [discoveries.catalogue_track(track(1, "Nouveau", 500, "Echo"))])

    items = discoveries.build(app, WEEK)
    assert [item["title"] for item in items] == ["Encore"]


def test_discoveries_are_empty_without_network_or_library(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    app.config.network = True
    fake = CatalogFake(related={100: [artist(500, "Echo")]},
                       top={500: [track(1, "Nouveau", 500, "Echo")]})
    app.deezer = fake
    app.config.network = False
    assert discoveries.build(app, WEEK) == []
    assert discoveries.get(app, WEEK) == {"week": WEEK, "items": []}
    with app.db() as conn:
        assert db.get_setting(conn, "discoveries:" + WEEK) is None

    empty = CatalogFake()
    app.config.network = True
    app.deezer = empty
    assert discoveries.build(app, WEEK) == []
    with app.db() as conn:
        assert db.get_setting(conn, discoveries.PROPOSED_SETTING) is None


def test_catalogue_is_called_without_an_open_database(app, tmp_path):
    """L'invariant du dépôt : aucune connexion SQLite tenue pendant un appel réseau."""
    library(app, tmp_path, {"Alpha": 100})
    app.config.network = True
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

    class StrictFake(CatalogFake):
        def related_artists(self, deezer_id, limit=10):
            assert active["count"] == 0, "a SQLite connection is open during related_artists"
            return super().related_artists(deezer_id, limit)

        def top_tracks(self, deezer_id, limit=10):
            assert active["count"] == 0, "a SQLite connection is open during top_tracks"
            return super().top_tracks(deezer_id, limit)

    app.db = tracked_db
    app.deezer = StrictFake(related={100: [artist(500, "Echo")]},
                            top={500: [track(1, "Nouveau", 500, "Echo")]})
    assert discoveries.build(app, WEEK)


def test_discoveries_are_deterministic_for_a_week(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    app.config.network = True
    related = {100: [artist(500, "Echo"), artist(600, "Foxtrot"), artist(700, "Golf")]}
    top = {500: [track(1, "Un", 500, "Echo"), track(2, "Deux", 500, "Echo"), track(3, "Trois", 500, "Echo")],
           600: [track(4, "Quatre", 600, "Foxtrot"), track(5, "Cinq", 600, "Foxtrot"), track(6, "Six", 600, "Foxtrot")],
           700: [track(7, "Sept", 700, "Golf"), track(8, "Huit", 700, "Golf"), track(9, "Neuf", 700, "Golf")]}
    app.deezer = CatalogFake(related=related, top=top)

    first = discoveries.build(app, WEEK)
    second = discoveries.build(app, WEEK)
    ids = [item["id"] for item in first]
    assert ids == [item["id"] for item in second]

    # La sélection garde 2 à 3 titres par artiste, puis mêle le tout avec la graine de la semaine.
    # La règle de popularité (positions 1, 4 et 7) choisit lesquels ; le tirage, lui, reste celui
    # de `random.Random(WEEK)`.
    by_artist: dict[str, list[int]] = {}
    for item in first:
        by_artist.setdefault(item["artist"], []).append(item["id"])
    assert {name: len(found) for name, found in by_artist.items()} == {"Echo": 3, "Foxtrot": 2, "Golf": 3}


def test_discovery_track_has_the_catalogue_album_shape(app, client, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    app.config.network = True
    raw = {"id": 501, "title": "Nouveau", "duration": 200, "isrc": "FR500",
           "artist": {"id": 500, "name": "Echo"},
           "album": {"id": 900, "title": "Un album", "cover_big": "https://cdn.example/c.jpg",
                     "release_date": "2026-01-01"}}
    fake = CatalogFake(
        related={100: [artist(500, "Echo")]},
        top={500: [track(501, "Nouveau", 500, "Echo", isrc="FR500")]},
        # La fiche d'album rend déjà des Track normalisés, comme `DeezerClient.album`.
        album={"id": 900, "title": "Un album", "artist": {"id": 500, "name": "Echo"},
               "release_date": "2026-01-01", "record_type": "album", "nb_tracks": 1,
               "cover_big": "https://cdn.example/c.jpg",
               "tracks": [DeezerClient._track(raw)]},
    )
    app.deezer = fake

    item = discoveries.build(app, WEEK)[0]
    status, body = client.get("/api/deezer/albums/900")
    assert status == 200
    reference = body["tracks"][0]
    assert set(item) == set(reference), "un titre de découverte a exactement la forme de la fiche d'album"
    assert {"id", "title", "artist", "duration", "isrc", "track_position", "disk_number", "cover"} <= set(item)
    assert item["in_library"] is None and item["liked"] is None


# ---------------------------------------------------------------- storage and routes

def test_discoveries_are_stored_and_served_without_the_network(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    app.config.network = True
    fake = CatalogFake(related={100: [artist(500, "Echo")]},
                       top={500: [track(1, "Nouveau", 500, "Echo")]})
    app.deezer = fake
    with app.db() as conn:
        db.set_setting(conn, "discoveries:2026-W40", [{"id": 40}])
        db.set_setting(conn, "discoveries:" + PREVIOUS, [{"id": 48}])

    body = discoveries.get(app, WEEK)
    assert body["week"] == WEEK and [item["title"] for item in body["items"]] == ["Nouveau"]
    calls = len(fake.calls)
    again = discoveries.get(app, WEEK)
    assert [item["id"] for item in again["items"]] == [item["id"] for item in body["items"]]
    assert len(fake.calls) == calls, "une semaine déjà construite ne redemande rien"
    with app.db() as conn:
        assert db.get_setting(conn, "discoveries:" + WEEK)
        assert db.get_setting(conn, "discoveries:" + PREVIOUS) == [{"id": 48}]
        assert db.get_setting(conn, "discoveries:2026-W40") is None, "les semaines plus vieilles partent"


def test_discoveries_route(app, client, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    app.config.network = True
    app.deezer = CatalogFake(related={100: [artist(500, "Echo")]},
                             top={500: [track(1, "Nouveau", 500, "Echo")]})
    status, body = client.get("/api/discoveries")
    assert status == 200
    assert body["week"] == discoveries.week()
    assert [item["title"] for item in body["items"]] == ["Nouveau"]

    app.config.network = False
    status, body = client.get("/api/discoveries")
    assert status == 200 and [item["title"] for item in body["items"]] == ["Nouveau"], \
        "la semaine déjà construite se lit hors ligne"


def test_week_keys_and_year_rollover():
    day = date(2026, 12, 7)
    assert discoveries.week(day) == "2026-W" + f"{day.isocalendar().week:02d}"
    assert discoveries.previous_week("2026-W50") == "2026-W49"
    assert discoveries.previous_week("2026-W01") == "2025-W52"
    assert discoveries.previous_week("pas une semaine") == ""


def test_scheduler_builds_the_selection_on_monday_only(app, tmp_path, monkeypatch):
    library(app, tmp_path, {"Alpha": 100})
    app.config.network = True
    fake = CatalogFake(related={100: [artist(500, "Echo")]},
                       top={500: [track(1, "Nouveau", 500, "Echo")]})
    app.deezer = fake
    app.config.network = True
    task = scheduler.Scheduler(app, first_delay=0)

    class Wednesday(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 2, 10, 0)

    monkeypatch.setattr(scheduler, "datetime", Wednesday)
    task._discoveries()
    assert fake.calls == []

    class Monday(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 7, 10, 0)

    monkeypatch.setattr(scheduler, "datetime", Monday)
    task._discoveries()
    assert fake.calls, "le lundi construit la sélection"
    assert task._get(scheduler.DISCOVERIES_SETTING) == discoveries.week()
    assert discoveries.get(app, discoveries.week())["items"]