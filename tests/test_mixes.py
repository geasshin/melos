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

def test_daily_mixes_are_deterministic_for_a_day(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 8, "Bravo": 8, "Charlie": 8}, added_at=_iso_days_ago(60))
    first = mixes.generate(app, "2026-12-06", force=True)
    # Les trente derniers ajouts gardent « Nouveautés » même quand rien n'est entré depuis un mois.
    assert [m["name"] for m in first] == ["Mix quotidien 1", "Mix quotidien 2", "Mix quotidien 3", "Nouveautés"]
    assert [m["kind"] for m in first] == ["daily", "daily", "daily", "recent"]

    snapshot = [(m["slot"], m["seed_artist_id"], m["hue"], _ids(app, m)) for m in first]
    second = mixes.generate(app, "2026-12-06", force=True)
    assert [(m["slot"], m["seed_artist_id"], m["hue"], _ids(app, m)) for m in second] == snapshot


def test_mixes_change_on_another_day_and_old_days_are_purged(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 8, "Bravo": 8, "Charlie": 8}, added_at=_iso_days_ago(60))
    day_one = [_ids(app, m) for m in mixes.generate(app, "2026-12-06", force=True)]
    day_two = [_ids(app, m) for m in mixes.generate(app, "2026-12-07", force=True)]
    assert day_one != day_two
    with app.db() as conn:
        days = [r[0] for r in conn.execute("SELECT DISTINCT day FROM mixes").fetchall()]
        slots = [r[0] for r in conn.execute("SELECT slot FROM mixes ORDER BY slot").fetchall()]
    assert days == ["2026-12-07"]
    assert slots == [1, 2, 3, 4]


def test_three_mixes_with_two_artists(app, tmp_path):
    _library(app, tmp_path, {"Duo A": 4, "Duo B": 4}, added_at=_iso_days_ago(60))
    items = mixes.generate(app, "2026-12-06", force=True)
    assert [m["kind"] for m in items] == ["daily", "daily", "daily", "recent"]
    assert all(m["track_count"] > 0 for m in items)


def test_three_mixes_with_a_single_artist(app, tmp_path):
    _library(app, tmp_path, {"Solo": 6}, added_at=_iso_days_ago(60))
    items = mixes.generate(app, "2026-12-06", force=True)
    assert [m["kind"] for m in items] == ["daily", "daily", "daily", "recent"]
    assert all(m["track_count"] > 0 for m in items)


def test_empty_library_yields_no_mix(app):
    assert mixes.generate(app, "2026-12-06", force=True) == []
    body = mixes.list_mixes(app)
    assert body == {"day": local_day(), "items": []}


def test_daily_mix_shape(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 15, "Bravo": 15, "Charlie": 15}, added_at=_iso_days_ago(60))
    items = mixes.generate(app, "2026-12-06", force=True)
    daily = [m for m in items if m["kind"] == "daily"]
    assert len(daily) == 3
    assert len({m["seed_artist_id"] for m in daily}) == 3

    for mix in daily:
        tracks = mixes.mix_detail(app, mix["id"])["tracks"]
        ids = [t["id"] for t in tracks]
        assert 20 <= len(ids) <= 40
        assert len(ids) == len(set(ids))
        artists = [t["artist_id"] for t in tracks]
        assert all(a != b for a, b in zip(artists, artists[1:])), "two tracks of the same artist back to back"

    seed_mix = daily[0]
    seed_tracks = mixes.mix_detail(app, seed_mix["id"])["tracks"]
    share = sum(1 for t in seed_tracks if t["artist_id"] == seed_mix["seed_artist_id"]) / len(seed_tracks)
    assert 0.3 <= share <= 0.5


def test_hue_is_stable_for_a_seed_artist(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 8, "Bravo": 8, "Charlie": 8}, added_at=_iso_days_ago(60))
    day_one = mixes.generate(app, "2026-12-06", force=True)[0]
    day_two = mixes.generate(app, "2026-12-07", force=True)[0]
    assert day_one["seed_artist_id"] == day_two["seed_artist_id"]
    assert day_one["hue"] == day_two["hue"]
    assert 0 <= day_one["hue"] <= 359


def test_affinity_ranks_played_artists_first(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 5, "Bravo": 5, "Charlie": 5})
    for track_id in lib["Charlie"]:
        _play(app, track_id, days_ago=0)
    items = mixes.generate(app, "2026-12-06", force=True)
    assert items[0]["seed_artist_id"] == _artist_id(app, "Charlie")


def test_related_artists_join_the_seed_mix(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 10, "Bravo": 10, "Charlie": 10, "Delta": 10})
    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = 100 WHERE name = 'Alpha'")
    fake = RelatedFake({100: [{"id": 900, "name": "Delta", "picture": None, "nb_fan": 12}]})
    app.deezer = fake

    items = mixes.generate(app, "2026-12-06", force=True)
    seed_mix = items[0]
    assert seed_mix["seed_artist_id"] == _artist_id(app, "Alpha")
    detail = mixes.mix_detail(app, seed_mix["id"])
    delta = _artist_id(app, "Delta")
    assert any(t["artist_id"] == delta for t in detail["tracks"])
    assert fake.calls == [100]
    assert len(lib["Delta"]) == 10


def test_ensure_today_generates_once_and_does_not_refetch(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 9, "Bravo": 9, "Charlie": 9})
    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = 100 WHERE name = 'Alpha'")
    fake = RelatedFake()
    app.deezer = fake

    first = mixes.ensure_today(app)
    second = mixes.ensure_today(app)
    assert first and [m["id"] for m in first] == [m["id"] for m in second]
    assert fake.calls == [100]


def test_related_artists_is_called_without_an_open_database(app, tmp_path):
    _library(app, tmp_path, {"Alpha": 5, "Bravo": 5, "Charlie": 5}, added_at=_iso_days_ago(60))
    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = 100 WHERE name = 'Alpha'")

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

    class StrictFake:
        def __init__(self) -> None:
            self.calls = 0

        def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
            self.calls += 1
            assert active["count"] == 0, "a SQLite connection is open during the Deezer call"
            return []

    strict = StrictFake()
    app.db = tracked_db
    app.deezer = strict
    assert len([m for m in mixes.generate(app, "2026-12-06", force=True) if m["kind"] == "daily"]) == 3
    assert strict.calls == 1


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


def test_recent_mix_survives_a_library_untouched_for_forty_days(app, tmp_path):
    """D10 : sans ajout depuis 40 jours, les trente derniers ajouts gardent le mix « Nouveautés »."""
    ids = [_add(app, tmp_path, ("Alpha", "Bravo", "Charlie")[i % 3], f"Titre {i}",
                added_at=_iso_days_ago(40 + i)) for i in range(45)]
    recent = _recent(mixes.generate(app, "2026-12-06", force=True))
    assert len(recent) == 1
    assert recent[0]["track_count"] == 30
    assert _ids(app, recent[0]) == ids[:30]          # du plus récent (40 jours) au plus ancien retenu


def test_recent_mix_keeps_every_addition_of_the_month_newest_first(app, tmp_path):
    """Quarante ajouts dans le mois : le mois l'emporte sur les trente derniers, tous y sont."""
    _library(app, tmp_path, {"Ancien": 10}, added_at=_iso_days_ago(90))
    ids = [_add(app, tmp_path, ("Alpha", "Bravo")[i % 2], f"Neuf {i}",
                added_at=_iso_days_ago(29 - i * 0.5)) for i in range(40)]
    recent = _recent(mixes.generate(app, "2026-12-06", force=True))
    assert len(recent) == 1
    assert recent[0]["track_count"] == 40
    assert _ids(app, recent[0]) == list(reversed(ids))


def test_recent_mix_takes_the_larger_set_when_the_month_is_short(app, tmp_path):
    """Trois ajouts dans le mois et vingt plus anciens : les trente derniers (ici 23) l'emportent."""
    old = [_add(app, tmp_path, "Ancien", f"Vieux {i}", added_at=_iso_days_ago(200 - i)) for i in range(20)]
    new = [_add(app, tmp_path, "Alpha", f"Neuf {i}", added_at=_iso_days_ago(3 - i)) for i in range(3)]
    recent = _recent(mixes.generate(app, "2026-12-06", force=True))
    assert _ids(app, recent[0]) == list(reversed(old + new))


def test_recent_mix_on_an_empty_library(app):
    assert mixes.generate(app, "2026-12-06", force=True) == []
    assert mixes.list_mixes(app)["items"] == []


def test_rediscover_mix_needs_eight_tracks(app, tmp_path):
    lib = _library(app, tmp_path, {"Alpha": 4, "Bravo": 4}, added_at=_iso_days_ago(90))
    ids = lib["Alpha"] + lib["Bravo"]
    for track_id in ids[:7]:
        _played_long_ago(app, track_id)
    assert not [m for m in mixes.generate(app, "2026-12-06", force=True) if m["kind"] == "rediscover"]

    _played_long_ago(app, ids[7])
    items = mixes.generate(app, "2026-12-06", force=True)
    rediscover = [m for m in items if m["kind"] == "rediscover"]
    assert len(rediscover) == 1
    assert rediscover[0]["name"] == "Redécouvertes" and rediscover[0]["hue"] == 190
    assert rediscover[0]["track_count"] == 8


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

    _library(app, tmp_path, {"Alpha": 8, "Bravo": 8, "Charlie": 8})
    status, body = client.get("/api/mixes")
    assert status == 200 and len(body["items"]) >= 3
    mix = body["items"][0]

    status, detail = client.get(f"/api/mixes/{mix['id']}")
    assert status == 200 and len(detail["tracks"]) == mix["track_count"]
    assert {"id", "title", "artist", "stream", "deletable"} <= set(detail["tracks"][0])

    status, body = client.get("/api/mixes/999999")
    assert status == 404 and body["error"]["code"] == "mix_not_found"

    status, body = client.post("/api/mixes/regenerate")
    assert status == 200 and len(body["items"]) >= 3
