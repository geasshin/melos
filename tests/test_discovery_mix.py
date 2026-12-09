"""Le mix « Découverte » (décision D11) : la sélection de la semaine devient un mix de la liste.

Une petite bibliothèque fictive et un faux catalogue : chaque artiste de la bibliothèque a deux artistes
liés absents, dix titres chacun. Rien ne touche au réseau.
"""
from __future__ import annotations

import itertools
from datetime import date, datetime, timedelta, timezone

from conftest import add_track
from melos import db, discoveries, mixes
from melos.deezer import DeezerClient
from melos.models import name_key

MONDAY = "2026-12-07"
WEDNESDAY = "2026-12-09"
SUNDAY = "2026-12-13"
NEXT_MONDAY = "2026-12-14"
WEEK = "2026-W50"

_COUNTER = itertools.count()


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


class CatalogFake:
    def __init__(self, related: dict[int, list[dict]], top: dict[int, list[dict]]):
        self.related = related
        self.top = top
        self.calls = 0

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls += 1
        return [dict(a) for a in self.related.get(int(deezer_id), [])][:limit]

    def top_tracks(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls += 1
        return [dict(t) for t in self.top.get(int(deezer_id), [])][:limit]


class Unreachable:
    """Un catalogue qu'on n'a pas le droit d'appeler : la preuve qu'un chemin reste hors réseau."""

    def related_artists(self, *a, **k):
        raise AssertionError("réseau appelé")

    top_tracks = related_artists


def _library(app, tmp_path) -> list[int]:
    ids = []
    for n, artist in enumerate(["Aimé A", "Aimé B", "Aimé C"]):
        for i in range(4):
            path = tmp_path / f"{n}-{i}-{next(_COUNTER)}.m4a"
            ids.append(add_track(app, path, f"{artist} {i}", artist, None, added_at=_ago(60), duration=200))
    seeds = []
    with app.db() as conn:
        for n, row in enumerate(conn.execute("SELECT id FROM artists ORDER BY id").fetchall()):
            conn.execute("UPDATE artists SET deezer_id = ? WHERE id = ?", (100 + n, row["id"]))
            seeds.append(100 + n)
    related: dict[int, list[dict]] = {}
    top: dict[int, list[dict]] = {}
    for n, seed in enumerate(seeds):
        artists = []
        for k in range(2):
            deezer_id = 900 + n * 10 + k
            name = f"Lié {n}-{k}"
            artists.append(DeezerClient._artist({"id": deezer_id, "name": name, "nb_fan": 10}))
            top[deezer_id] = [DeezerClient._track({
                "id": deezer_id * 100 + i, "title": f"{name} titre {i}", "duration": 200,
                "artist": {"id": deezer_id, "name": name},
                "album": {"id": deezer_id * 10, "title": f"{name} album",
                          "cover_xl": f"https://cdn-images.dzcdn.net/images/cover/{deezer_id}/1000x1000.jpg"},
            }) for i in range(10)]
        related[seed] = artists
    app.deezer = CatalogFake(related, top)
    app.config.network = True
    return ids


def _by_kind(summaries: list[dict]) -> dict[str, dict]:
    return {m["kind"]: m for m in summaries}


def _order(app, day: str) -> list[tuple[str, str]]:
    """Les entrées du mix Découverte du jour, dans l'ordre d'écoute, en (titre, artiste)."""
    mix = _by_kind(mixes.generate(app, day, force=True))["discovery"]
    detail = mixes.mix_detail(app, mix["id"])
    assert not detail["tracks"], "le mix Découverte ne porte que des titres du catalogue"
    return [(e["title"], e["artist"]) for e in sorted(detail["catalog"], key=lambda e: e["position"])]


# ---------------------------------------------------------------- dans la liste des mix

def test_discovery_mix_is_in_the_list_and_holds_the_week_selection(app, tmp_path):
    _library(app, tmp_path)
    found = _by_kind(mixes.generate(app, MONDAY, force=True))
    mix = found["discovery"]
    assert mix["name"] == "Découverte" and mix["slot"] == mixes.DISCOVERY_SLOT
    selection = discoveries.get(app, discoveries.week(date.fromisoformat(MONDAY)))["items"]
    assert selection and mix["track_count"] == len(selection)
    assert mix["duration"] == 200 * len(selection)
    assert mix["covers"] and all(c.startswith("/api/image?u=https%3A%2F%2F") for c in mix["covers"])

    detail = mixes.mix_detail(app, mix["id"])
    pairs = {(e["title"], e["artist"]) for e in detail["catalog"]}
    assert pairs == {(t["title"], t["artist"]) for t in selection}
    assert sorted(e["position"] for e in detail["catalog"]) == list(range(len(selection)))
    assert all(e["in_library"] is None and e["liked"] is None for e in detail["catalog"])


def test_discovery_mix_is_listed_through_the_api(app, client, tmp_path):
    _library(app, tmp_path)
    status, body = client.get("/api/mixes")
    assert status == 200
    kinds = [m["kind"] for m in body["items"]]
    assert kinds[-1] == "discovery", "le mix Découverte ferme la liste (créneau 7)"
    status, detail = client.get(f"/api/mixes/{body['items'][-1]['id']}")
    assert status == 200 and detail["catalog"] and detail["tracks"] == []


# ---------------------------------------------------------------- graine hebdomadaire

def test_discovery_mix_is_the_same_all_week(app, tmp_path):
    _library(app, tmp_path)
    monday = _order(app, MONDAY)
    assert len(monday) >= 10
    assert _order(app, MONDAY) == monday, "deux tirages du même jour diffèrent"
    assert _order(app, WEDNESDAY) == monday, "le mix bouge au milieu de la semaine"
    assert _order(app, SUNDAY) == monday, "le mix bouge avant la fin de la semaine"


def test_discovery_mix_changes_with_the_week(app, tmp_path):
    _library(app, tmp_path)
    selection = discoveries.get(app, WEEK)["items"]
    # Deux graines sur la même sélection : l'ordre change avec la semaine.
    this_week = [t["title"] for t in mixes.discovery_order(selection, WEEK)]
    other_week = [t["title"] for t in mixes.discovery_order(selection, "2026-W51")]
    assert sorted(this_week) == sorted(other_week) and this_week != other_week
    # De bout en bout : la semaine suivante, d'autres titres (la semaine écoulée est exclue).
    first = _order(app, MONDAY)
    after = _order(app, NEXT_MONDAY)
    assert after and not set(after) & set(first), "la semaine suivante reprend des titres"


def test_discovery_mix_spaces_its_artists(app, tmp_path):
    _library(app, tmp_path)
    for day in (MONDAY, NEXT_MONDAY):
        artists = [name_key(artist) for _, artist in _order(app, day)]
        assert not [a for a, b in zip(artists, artists[1:]) if a == b], f"{day} : un artiste deux fois de suite"


# ---------------------------------------------------------------- sans réseau

def test_without_network_and_nothing_stored_there_is_no_slot(app, client, tmp_path):
    _library(app, tmp_path)
    app.config.network = False
    app.deezer = Unreachable()
    kinds = [m["kind"] for m in mixes.generate(app, MONDAY, force=True)]
    assert "discovery" not in kinds and kinds, "les autres mix restent, celui-ci est absent"
    status, body = client.get("/api/mixes")
    assert status == 200 and all(m["kind"] != "discovery" for m in body["items"])
    assert all(m["track_count"] > 0 for m in body["items"]), "aucun mix vide affiché"


def test_a_stored_selection_joins_a_day_already_drawn_without_the_network(app, tmp_path):
    _library(app, tmp_path)
    selection = discoveries.get(app, WEEK)["items"]   # gardée, comme le planificateur la garde
    assert selection
    with app.db() as conn:
        conn.execute("DELETE FROM mixes")
    app.config.network = False
    app.deezer = Unreachable()
    with app.db() as conn:
        saved = db.get_setting(conn, "discoveries:" + WEEK)
        conn.execute("DELETE FROM settings WHERE key = ?", ("discoveries:" + WEEK,))
    assert "discovery" not in [m["kind"] for m in mixes.generate(app, MONDAY, force=True)]
    with app.db() as conn:
        db.set_setting(conn, "discoveries:" + WEEK, saved)
    # Le jour est déjà tiré : la lecture suivante (sans force) ajoute le mix, sans réseau.
    found = _by_kind(mixes.generate(app, MONDAY))
    assert "discovery" in found and found["discovery"]["track_count"] == len(selection)
    assert "daily" in found, "le mix quotidien déjà tiré reste"


# ---------------------------------------------------------------- une découverte gardée depuis

def test_a_discovery_kept_since_is_flagged_in_the_library(app, tmp_path):
    _library(app, tmp_path)
    mix = _by_kind(mixes.generate(app, MONDAY, force=True))["discovery"]
    entry = mixes.mix_detail(app, mix["id"])["catalog"][0]
    kept = add_track(app, tmp_path / "kept.m4a", entry["title"], entry["artist"], None, added_at=_ago(0))
    again = {(e["title"], e["artist"]): e for e in mixes.mix_detail(app, mix["id"])["catalog"]}
    found = again[(entry["title"], entry["artist"])]
    assert found["in_library"] == kept and found["liked"] is True
    assert sum(1 for e in again.values() if e["in_library"]) == 1
