"""Daily mixes: affinity, determinism, slots, purging, shapes and routes."""
from __future__ import annotations

import itertools
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from conftest import add_track
from melos import mixes
from melos.models import name_key
from melos.scheduler import local_day

_COUNTER = itertools.count()


def _iso_days_ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _add(app, tmp_path, artist: str, title: str, added_at: str | None = None,
         album: str | None = None) -> int:
    slug = name_key(artist).replace(" ", "-")
    path = tmp_path / f"{slug}-{next(_COUNTER)}.m4a"
    extra = {"added_at": added_at} if added_at else {}
    return add_track(app, path, title, artist, album, **extra)


def _library(app, tmp_path, counts: dict[str, int], added_at: str | None = None) -> dict[str, list[int]]:
    return {
        artist: [_add(app, tmp_path, artist, f"{artist} morceau {i}", added_at=added_at)
                 for i in range(count)]
        for artist, count in counts.items()
    }


def _artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()[0])


def _ids(app, mix: dict) -> list[int]:
    return [t["id"] for t in mixes.mix_detail(app, mix["id"])["tracks"]]


def _play(app, track_id: int, days_ago: float) -> None:
    with app.db() as conn:
        conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, 180, 1)",
                     (track_id, _iso_days_ago(days_ago)))


def _played_long_ago(app, track_id: int, days: float = 40, count: int = 2) -> None:
    with app.db() as conn:
        conn.execute("UPDATE tracks SET play_count = ?, last_played_at = ? WHERE id = ?",
                     (count, _iso_days_ago(days), track_id))


class RelatedFake:
    def __init__(self, mapping: dict[int, list[dict]] | None = None):
        self.mapping = mapping or {}
        self.calls: list[int] = []

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls.append(deezer_id)
        return [dict(a) for a in self.mapping.get(deezer_id, [])][:limit]


# ---------------------------------------------------------------- generation

def test_daily_mix_is_deterministic_for_a_day(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 8, "Bravo": 8, "Charlie": 8}, added_at=_iso_days_ago(60))
    first = mixes.generate(app, "2026-12-06", force=True)
    # D10 : les trente derniers ajouts gardent « Nouveautés » même dans une petite bibliothèque.
    assert [m["name"] for m in first] == ["Mix quotidien", "Nouveautés"]
    assert [m["kind"] for m in first] == ["daily", "recent"]

    snapshot = [(m["slot"], m["hue"], _ids(app, m)) for m in first]
    second = mixes.generate(app, "2026-12-06", force=True)
    assert [(m["slot"], m["hue"], _ids(app, m)) for m in second] == snapshot


def test_mixes_change_on_another_day_and_old_days_are_purged(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 8, "Bravo": 8, "Charlie": 8}, added_at=_iso_days_ago(60))
    day_one = [_ids(app, m) for m in mixes.generate(app, "2026-12-06", force=True)]
    day_two = [_ids(app, m) for m in mixes.generate(app, "2026-12-07", force=True)]
    assert day_one != day_two
    with app.db() as conn:
        days = [r[0] for r in conn.execute("SELECT DISTINCT day FROM mixes").fetchall()]
        slots = [r[0] for r in conn.execute("SELECT slot FROM mixes ORDER BY slot").fetchall()]
    assert days == ["2026-12-07"]
    assert slots == [1, 4]


def test_one_daily_mix_with_two_artists(app, tmp_path):
    _library(app, tmp_path, {"Duo A": 4, "Duo B": 4}, added_at=_iso_days_ago(60))
    items = mixes.generate(app, "2026-12-06", force=True)
    assert [m["kind"] for m in items] == ["daily", "recent"]
    assert items[0]["track_count"] == 8


def test_one_daily_mix_with_a_single_artist(app, tmp_path):
    _library(app, tmp_path, {"Solo": 6}, added_at=_iso_days_ago(60))
    items = mixes.generate(app, "2026-12-06", force=True)
    assert [m["kind"] for m in items] == ["daily", "recent"]
    assert items[0]["track_count"] == 6


def test_empty_library_yields_no_mix(app):
    assert mixes.generate(app, "2026-12-06", force=True) == []
    body = mixes.list_mixes(app)
    assert body == {"day": local_day(), "items": []}


def test_daily_mix_shape(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 30, "Bravo": 30, "Charlie": 30}, added_at=_iso_days_ago(60))
    items = mixes.generate(app, "2026-12-06", force=True)
    daily = [m for m in items if m["kind"] == "daily"]
    assert len(daily) == 1 and daily[0]["seed_artist_id"] is None

    detail = mixes.mix_detail(app, daily[0]["id"])
    ids = [t["id"] for t in detail["tracks"]]
    assert len(ids) == 30, "trente titres, toujours (décision du 10 décembre 2026)"
    assert len(ids) == len(set(ids))
    assert detail["catalog"] == [], "sans réseau, aucune découverte"
    artists = [t["artist_id"] for t in detail["tracks"]]
    assert all(a != b for a, b in zip(artists, artists[1:])), "two tracks of the same artist back to back"


def test_daily_mix_is_thirty_titles_whatever_the_duration(app, tmp_path):
    """La taille ne se calcule plus sur la durée moyenne (décision du 10 décembre 2026) : un mix de
    trois minutes ou de six minutes fait trente titres."""
    _library(app, tmp_path, {"Alpha": 40, "Bravo": 40}, added_at=_iso_days_ago(60))
    with app.db() as conn:
        conn.execute("UPDATE tracks SET duration = 200")
    assert mixes.generate(app, "2026-12-06", force=True)[0]["track_count"] == 30
    with app.db() as conn:
        conn.execute("UPDATE tracks SET duration = 100")
    assert mixes.generate(app, "2026-12-07", force=True)[0]["track_count"] == 30


def test_hue_is_stable_for_the_daily_mix(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 8, "Bravo": 8, "Charlie": 8}, added_at=_iso_days_ago(60))
    day_one = mixes.generate(app, "2026-12-06", force=True)[0]
    day_two = mixes.generate(app, "2026-12-07", force=True)[0]
    assert day_one["hue"] == day_two["hue"]
    assert 0 <= day_one["hue"] <= 359


def test_affinity_ranks_played_artists_first(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 5, "Bravo": 5, "Charlie": 5})
    for track_id in lib["Charlie"]:
        _play(app, track_id, days_ago=0)
    assert mixes.affinity_artists(app, 1)[0]["id"] == _artist_id(app, "Charlie")


def test_four_mixes_at_most_and_no_rediscover(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 20, "Bravo": 20}, added_at=_iso_days_ago(90))
    ids = lib["Alpha"] + lib["Bravo"]
    for track_id in ids[:10]:
        _play(app, track_id, days_ago=2)
    for track_id in ids[10:20]:
        _played_long_ago(app, track_id)
    _library(app, tmp_path, {"Charlie": 6})
    kinds = [m["kind"] for m in mixes.generate(app, "2026-12-06", force=True)]
    assert kinds == ["daily", "recent", "loop"]


def _recent(items: list[dict]) -> list[dict]:
    return [m for m in items if m["kind"] == "recent"]


def test_recent_mix_needs_five_tracks(app, tmp_path):
    new_ids = [_add(app, tmp_path, "Alpha", f"Neuf {i}") for i in range(4)]
    assert not _recent(mixes.generate(app, "2026-12-06", force=True))

    new_ids.append(_add(app, tmp_path, "Bravo", "Neuf 4"))
    items = mixes.generate(app, "2026-12-06", force=True)
    recent = _recent(items)
    assert len(recent) == 1
    assert recent[0]["name"] == "Nouveautés"
    assert recent[0]["subtitle"] == "Les derniers ajouts à la bibliothèque"
    # Fixed hue 35 unless a daily mix already uses that ink: every mix of the day gets its own ink.
    sectors = [m["hue"] // 60 for m in items]
    assert len(sectors) == len(set(sectors))
    assert recent[0]["track_count"] == 5
    assert _ids(app, recent[0]) == list(reversed(new_ids))


def test_recent_mix_holds_thirty_liked_titles_however_old(app, tmp_path):
    """« Nouveautés » ne regarde plus la date d'ajout (décision du 10 décembre 2026) : les trente
    derniers titres aimés, même ajoutés il y a quarante jours."""
    ids = [_add(app, tmp_path, ("Alpha", "Bravo", "Charlie")[i % 3], f"Titre {i}",
                added_at=_iso_days_ago(40 + i)) for i in range(45)]
    recent = _recent(mixes.generate(app, "2026-12-06", force=True))
    assert len(recent) == 1
    assert recent[0]["track_count"] == 30
    assert set(_ids(app, recent[0])) <= set(ids)


def test_recent_mix_takes_the_thirty_most_recent_likes(app, tmp_path):
    """Quarante titres aimés : les trente derniers likes, pas les quarante du mois."""
    _library(app, tmp_path, {"Ancien": 10}, added_at=_iso_days_ago(90))
    ids = [_add(app, tmp_path, ("Alpha", "Bravo")[i % 2], f"Neuf {i}",
                added_at=_iso_days_ago(29 - i * 0.5)) for i in range(40)]
    recent = _recent(mixes.generate(app, "2026-12-06", force=True))
    assert len(recent) == 1
    assert recent[0]["track_count"] == 30
    assert _ids(app, recent[0]) == list(reversed(ids[-30:]))


def test_recent_mix_takes_the_larger_set_when_the_month_is_short(app, tmp_path):
    """Trois titres aimés récemment et vingt plus anciens : les vingt-trois sont là, ils tiennent."""
    old = [_add(app, tmp_path, "Ancien", f"Vieux {i}", added_at=_iso_days_ago(200 - i)) for i in range(20)]
    new = [_add(app, tmp_path, "Alpha", f"Neuf {i}", added_at=_iso_days_ago(3 - i)) for i in range(3)]
    recent = _recent(mixes.generate(app, "2026-12-06", force=True))
    assert _ids(app, recent[0]) == list(reversed(old + new))


def test_recent_mix_holds_liked_tracks_only(app, tmp_path):
    """Audit du 9 décembre, constat 8 : « Nouveautés » se présente comme les derniers ajouts à la
    bibliothèque, qui est la liste des titres aimés (D4). Une écoute de passage et une sortie du Radar
    non aimées, plus récentes que tout, n'y entrent pas ; aimées, elles y entrent."""
    liked = [_add(app, tmp_path, "Alpha", f"Aimé {i}", added_at=_iso_days_ago(10 - i)) for i in range(5)]
    passing = _add(app, tmp_path, "Bravo", "Écoute de passage", added_at=_iso_days_ago(1))
    radar = _add(app, tmp_path, "Charlie", "Sortie du Radar", added_at=_iso_days_ago(0.5))
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0, liked_at = NULL, source = 'search' WHERE id = ?", (passing,))
        conn.execute("UPDATE tracks SET liked = 0, liked_at = NULL, source = 'radar' WHERE id = ?", (radar,))
    recent = _recent(mixes.generate(app, "2026-12-06", force=True))
    assert _ids(app, recent[0]) == list(reversed(liked))

    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1, liked_at = ? WHERE id = ?", (_iso_days_ago(0), passing))
    recent = _recent(mixes.generate(app, "2026-12-06", force=True))
    assert _ids(app, recent[0]) == [passing] + list(reversed(liked))


def test_recent_mix_on_an_empty_library(app):
    assert mixes.generate(app, "2026-12-06", force=True) == []
    assert mixes.list_mixes(app)["items"] == []


def test_loop_mix_needs_eight_tracks_played_in_fourteen_days(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 5, "Bravo": 5}, added_at=_iso_days_ago(60))
    ids = lib["Alpha"] + lib["Bravo"]
    for track_id in ids[:7]:
        _play(app, track_id, days_ago=2)
    assert not [m for m in mixes.generate(app, "2026-12-06", force=True) if m["kind"] == "loop"]

    _play(app, ids[7], days_ago=2)
    items = mixes.generate(app, "2026-12-06", force=True)
    loop = [m for m in items if m["kind"] == "loop"]
    assert len(loop) == 1
    assert loop[0]["name"] == "En boucle"
    assert 0 <= loop[0]["hue"] <= 359
    assert len({m["hue"] // 60 for m in items}) == len(items)  # une encre par mix du jour
    assert loop[0]["track_count"] == 8
    assert loop[0]["subtitle"]
    assert _ids(app, loop[0]) == ids[:8]

    again = [m for m in mixes.generate(app, "2026-12-06", force=True) if m["kind"] == "loop"]
    assert _ids(app, again[0]) == _ids(app, loop[0])


def test_loop_mix_ignores_plays_older_than_fourteen_days(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 10}, added_at=_iso_days_ago(60))
    ids = lib["Alpha"]
    for _ in range(3):
        _play(app, ids[0], days_ago=1)
    for track_id in ids[1:8]:
        _play(app, track_id, days_ago=3)
    _play(app, ids[8], days_ago=20)
    _play(app, ids[8], days_ago=21)

    loop = [m for m in mixes.generate(app, "2026-12-06", force=True) if m["kind"] == "loop"][0]
    played = _ids(app, loop)
    assert played == ids[:8]          # le plus écouté d'abord, puis les huit de la quinzaine
    assert ids[8] not in played, "une écoute de plus de quatorze jours ne compte pas"


def test_loop_mix_ignores_plays_shorter_than_thirty_seconds(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 9}, added_at=_iso_days_ago(60))
    ids = lib["Alpha"]
    for track_id in ids[1:9]:
        _play(app, track_id, days_ago=1)
    with app.db() as conn:
        for _ in range(6):
            conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, 10, 0)",
                         (ids[0], _iso_days_ago(1)))

    loop = [m for m in mixes.generate(app, "2026-12-06", force=True) if m["kind"] == "loop"][0]
    assert loop["track_count"] == 8
    assert ids[0] not in _ids(app, loop)


def test_mix_summary_fields(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 6, "Bravo": 6, "Charlie": 6})
    mix = mixes.generate(app, "2026-12-06", force=True)[0]
    assert set(mix) == {"id", "slot", "kind", "name", "subtitle", "day", "track_count", "duration", "covers",
                        "seed_artist_id", "hue"}
    assert mix["day"] == "2026-12-06" and mix["duration"] > 0 and mix["subtitle"]


# ---------------------------------------------------------------- routes

def test_mix_routes(app, client, tmp_path):
    status, body = client.get("/api/mixes")
    assert status == 200 and body["items"] == [] and body["day"] == local_day()

    _library(app, tmp_path, {"Alpha": 8, "Bravo": 8, "Charlie": 8}, added_at=_iso_days_ago(60))
    _library(app, tmp_path, {"Delta": 5})
    status, body = client.get("/api/mixes")
    assert status == 200 and [m["name"] for m in body["items"]] == ["Mix quotidien", "Nouveautés"]
    mix = body["items"][0]

    status, detail = client.get(f"/api/mixes/{mix['id']}")
    assert status == 200 and len(detail["tracks"]) + len(detail["catalog"]) == mix["track_count"]
    assert {"id", "title", "artist", "stream", "deletable"} <= set(detail["tracks"][0])

    status, body = client.get("/api/mixes/999999")
    assert status == 404 and body["error"]["code"] == "mix_not_found"

    status, body = client.post("/api/mixes/regenerate")
    assert status == 200 and len(body["items"]) == 2
