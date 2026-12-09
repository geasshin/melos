"""Les règles du mix Découverte (D11 et décision du 9 décembre 2026 au soir).

Deux familles : un titre de la bibliothèque jamais aimé redevient éligible ; le registre
`discoveries:proposed` ne rend jamais un titre déjà proposé. Chaque test porte une mutation
dans le compte rendu du lot : retirer la règle du code doit le faire échouer.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone

from conftest import add_track
from melos import db, discoveries
from melos.deezer import DeezerClient
from melos.models import name_key

WEEK = "2026-W50"           # lundi 7 décembre 2026
NEXT_WEEK = "2026-W51"
PREVIOUS = "2026-W49"

_COUNTER = itertools.count()


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


class CatalogFake:
    """Un catalogue de test qui note chaque appel, pour prouver qui est moissonné."""

    def __init__(self, related: dict[int, list[dict]] | None = None,
                 top: dict[int, list[dict]] | None = None):
        self.related = related or {}
        self.top = top or {}
        self.calls: list[tuple[str, int]] = []

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls.append(("related", int(deezer_id)))
        return [dict(a) for a in self.related.get(int(deezer_id), [])][:limit]

    def top_tracks(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls.append(("top", int(deezer_id)))
        return [dict(t) for t in self.top.get(int(deezer_id), [])][:limit]


def artist(deezer_id: int, name: str) -> dict:
    return DeezerClient._artist({"id": deezer_id, "name": name, "nb_fan": 10})


def track(deezer_id: int, title: str, artist_id: int, artist_name: str,
          release_date: str | None = "2026-01-01") -> dict:
    return DeezerClient._track({
        "id": deezer_id, "title": title, "duration": 200,
        "artist": {"id": artist_id, "name": artist_name},
        "album": {"id": 7000 + deezer_id, "title": "Un album",
                  "cover_big": "https://cdn.example/c.jpg", "release_date": release_date},
    })


def top_tracks(deezer_id: int, count: int, prefix: str,
               release_date: str = "2026-01-01") -> list[dict]:
    return [track(deezer_id * 100 + position, f"{prefix} {position}", deezer_id, prefix,
                  release_date=release_date) for position in range(1, count + 1)]


def library(app, tmp_path, artists: dict[str, int]) -> dict[str, int]:
    """Un titre aimé par artiste (import), avec son identifiant catalogue."""
    ids = {}
    for name, deezer_id in artists.items():
        ids[name] = add_track(app, tmp_path / f"{name_key(name)}-lib.m4a", f"Titre {name}", name)
        with app.db() as conn:
            conn.execute("UPDATE artists SET deezer_id = ? WHERE name = ?", (deezer_id, name))
    return ids


def rediscovery(app, tmp_path, title: str, artist_name: str = "Alpha", plays: int = 2,
                added_days: float = 20, liked: int = 0, present: bool = True,
                isrc: str | None = None) -> int:
    """Un titre de la bibliothèque non aimé, avec son historique et son fichier."""
    path = tmp_path / f"redis-{next(_COUNTER)}.m4a"
    if present:
        path.write_bytes(b"x")
    track_id = add_track(app, path, title, artist_name, None, source="search",
                         added_at=_ago(added_days), duration=200, isrc=isrc)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = ?, play_count = ? WHERE id = ?",
                     (liked, plays, track_id))
    return track_id


def titles(items: list[dict]) -> list[str]:
    return [item["title"] for item in items]


def registry(app) -> list[dict]:
    with app.db() as conn:
        saved = db.get_setting(conn, discoveries.PROPOSED_SETTING)
    return saved if isinstance(saved, list) else []


def _one_related(app) -> CatalogFake:
    """Un catalogue minimal : Alpha (l'artiste d'affinité) est lié à Echo, qui a un titre neuf."""
    fake = CatalogFake(related={100: [artist(500, "Echo")]},
                       top={500: [track(5001, "Nouveau", 500, "Echo")]})
    app.deezer = fake
    app.config.network = True
    return fake


# ---------------------------------------------------------------- règle 1 : un titre entendu revient

def test_a_library_track_heard_twice_comes_back(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20)
    _one_related(app)

    items = discoveries.build(app, WEEK)
    assert "Rappel" in titles(items), "un titre jamais aimé, écouté deux fois, devrait revenir"
    item = next(entry for entry in items if entry["title"] == "Rappel")
    assert item["id"] is None and item["artist"] == "Alpha" and item["in_library"] is None, \
        "il garde la forme du catalogue et sera reconnu par titre et artiste"


def test_the_same_library_track_liked_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20, liked=1)
    _one_related(app)
    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_the_same_library_track_heard_four_times_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=4, added_days=20)
    _one_related(app)
    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_the_same_library_track_added_yesterday_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=0.5)
    _one_related(app)
    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_a_library_track_without_its_file_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20, present=False)
    _one_related(app)
    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_a_library_track_of_an_artist_outside_the_five_stays_out(app, tmp_path):
    names = {"Alpha": 100, "Bravo": 101, "Charlie": 102, "Delta": 103, "Echo": 104, "Zulu": 105}
    library(app, tmp_path, names)
    # Deux titres aimés chez les cinq premiers : Zulu reste sixième malgré son titre entendu.
    for name in ("Alpha", "Bravo", "Charlie", "Delta", "Echo"):
        add_track(app, tmp_path / f"{name_key(name)}-2.m4a", f"Autre {name}", name)
    rediscovery(app, tmp_path, "Rappel", artist_name="Zulu", plays=2, added_days=20)
    fake = CatalogFake(related={100: [artist(500, "Lié")]},
                       top={500: [track(5001, "Nouveau", 500, "Lié")]})
    app.deezer = fake
    app.config.network = True

    assert "Rappel" not in titles(discoveries.build(app, WEEK)), \
        "seuls les cinq artistes d'affinité peuvent rendre un titre de la bibliothèque éligible"


# ---------------------------------------------------------------- règle 2 : registre cumulatif

def test_an_empty_registry_blocks_nothing(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    assert registry(app) == []
    assert "Nouveau" in titles(discoveries.build(app, WEEK))


def test_a_track_already_proposed_never_returns(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    with app.db() as conn:
        db.set_setting(conn, discoveries.PROPOSED_SETTING,
                       [{"title": "Nouveau", "artist": "Echo", "isrc": None, "week": PREVIOUS}])

    assert "Nouveau" not in titles(discoveries.build(app, WEEK)), \
        "un titre déjà proposé ne revient jamais, même neuf"


def test_a_rediscovery_already_proposed_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20)
    _one_related(app)
    with app.db() as conn:
        db.set_setting(conn, discoveries.PROPOSED_SETTING,
                       [{"title": "Rappel", "artist": "Alpha", "isrc": None, "week": PREVIOUS}])

    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_the_registry_keeps_every_proposal_with_its_week(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    items = discoveries.build(app, WEEK)
    entries = {(entry["title"], entry["artist"]): entry for entry in registry(app)}
    for item in items:
        assert (item["title"], item["artist"]) in entries, f"{item['title']} absent du registre"
        assert entries[(item["title"], item["artist"])]["week"] == WEEK


def test_the_registry_forgets_entries_older_than_twelve_months(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    with app.db() as conn:
        db.set_setting(conn, discoveries.PROPOSED_SETTING, [
            {"title": "Vieux", "artist": "Echo", "isrc": None, "week": "2025-W48"},
            {"title": "Limite", "artist": "Echo", "isrc": None, "week": "2025-W49"},
            {"title": "Garde", "artist": "Echo", "isrc": None, "week": "2026-W01"},
        ])

    discoveries.build(app, WEEK)
    kept = {entry["title"] for entry in registry(app)}
    assert "Vieux" not in kept, "une entrée de plus de douze mois part à l'écriture"
    assert {"Limite", "Garde"} <= kept, "les entrées dans les douze mois restent"
    assert "Nouveau" in kept, "la proposition de la semaine entre dans le registre"


def test_the_registry_stays_put_when_the_selection_is_empty(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20)
    app.config.network = False
    app.deezer = CatalogFake()
    assert discoveries.build(app, WEEK) == []
    assert registry(app) == []


# ---------------------------------------------------------------- règle 3 : le récent devant

def test_a_short_recent_harvest_is_completed_with_older_releases(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    fake = CatalogFake(
        related={100: [artist(500, "Echo"), artist(600, "Foxtrot"), artist(700, "Golf")]},
        top={500: top_tracks(500, 2, "Echo"),
             600: top_tracks(600, 2, "Foxtrot"),
             700: top_tracks(700, 3, "Golf", release_date="2020-01-01")},
    )
    app.deezer = fake
    app.config.network = True

    items = discoveries.build(app, WEEK)
    found = titles(items)
    recent = ["Echo 1", "Echo 2", "Foxtrot 1", "Foxtrot 2"]
    assert all(title in found for title in recent), "les quatre sorties récentes sont gardées"
    assert any(title.startswith("Golf") for title in found), \
        "quatre titres récents ne suffisent pas : la sélection se complète avec les anciens"


def test_a_full_recent_harvest_leaves_the_older_ones_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    fake = CatalogFake(
        related={100: [artist(500, "Echo"), artist(600, "Foxtrot"), artist(700, "Golf"),
                       artist(800, "Hotel"), artist(900, "India"), artist(950, "Juliet")]},
        top={500: top_tracks(500, 10, "Echo"),
             600: top_tracks(600, 10, "Foxtrot"),
             700: top_tracks(700, 10, "Golf"),
             800: top_tracks(800, 10, "Hotel"),
             900: top_tracks(900, 2, "India"),
             950: top_tracks(950, 3, "Juliet", release_date="2020-01-01")},
    )
    app.deezer = fake
    app.config.network = True

    items = discoveries.build(app, WEEK)
    found = titles(items)
    recent = [title for title in found if not title.startswith("Juliet")]
    assert len(recent) == 12, "douze titres récents, la moisson pleine"
    assert not any(title.startswith("Juliet") for title in found), \
        "douze titres récents : aucun ancien n'est appelé"


def test_a_track_without_a_known_year_stays_eligible(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    unknown = track(5001, "Sans année", 500, "Echo", release_date=None)
    fake = CatalogFake(related={100: [artist(500, "Echo")]}, top={500: [unknown]})
    app.deezer = fake
    app.config.network = True

    assert "Sans année" in titles(discoveries.build(app, WEEK))
