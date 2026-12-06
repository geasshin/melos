"""Smart playlists: a stored rule, tracks recomputed on every read.

The fixture library is fixed by hand so each rule's expected set can be read
from the table in the module docstring: six tracks, four artists, six years.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from conftest import add_track


def _days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture()
def library(app, tmp_path):
    """Six tracks:

    key     artist  year  liked  plays  last played  duration
    aube    Alpha   1994  1      12     90 days      180
    brume   Alpha   1999  0       2      2 days      240
    cime    Beta    2004  1      30      1 day       200
    delta   Gamma   1990  0       0      never       300
    echo    Alpha   1995  1       5      never       120
    fable   Delta   2010  0       1    200 days      400
    """
    tracks: dict[str, int] = {}
    specs = (
        ("aube", "Aube", "Alpha", "Premier", 1994, 180.0),
        ("brume", "Brume", "Alpha", "Premier", 1999, 240.0),
        ("cime", "Cime", "Beta", "Second", 2004, 200.0),
        ("delta", "Delta", "Gamma", None, 1990, 300.0),
        ("echo", "Écho", "Alpha", "Premier", 1995, 120.0),
        ("fable", "Fable", "Delta", None, 2010, 400.0),
    )
    for key, title, artist, album, year, duration in specs:
        tracks[key] = add_track(app, tmp_path / f"{key}.m4a", title, artist, album,
                                year=year, duration=duration)

    states = {
        "aube": (1, 12, _days_ago(90)),
        "brume": (0, 2, _days_ago(2)),
        "cime": (1, 30, _days_ago(1)),
        "delta": (0, 0, None),
        "echo": (1, 5, None),
        "fable": (0, 1, _days_ago(200)),
    }
    with app.db() as conn:
        for key, (liked, plays, last_played) in states.items():
            conn.execute(
                "UPDATE tracks SET liked = ?, play_count = ?, last_played_at = ? WHERE id = ?",
                (liked, plays, last_played, tracks[key]),
            )
        artists = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM artists")}
    return {"tracks": tracks, "artists": artists}


def _create(client, name: str, rules) -> dict:
    status, body = client.post("/api/smart-playlists", {"name": name, "rules": rules})
    assert status == 200, body
    return body["playlist"]


def _detail(client, playlist_id: int) -> dict:
    status, body = client.get(f"/api/smart-playlists/{playlist_id}")
    assert status == 200, body
    return body


def test_artists_and_liked_only_match(library, client):
    alpha = library["artists"]["Alpha"]
    playlist = _create(client, "Alpha aimés", {"artists": [alpha], "liked": True})

    assert playlist["track_count"] == 2
    body = _detail(client, playlist["id"])
    assert [t["id"] for t in body["tracks"]] == [library["tracks"]["aube"], library["tracks"]["echo"]]
    assert all(t["artist"] == "Alpha" and t["liked"] is True for t in body["tracks"])
    assert body["playlist"]["rules"] == {"artists": [alpha], "liked": True}


def test_decade_rule(library, client):
    playlist = _create(client, "Années 90", {"decade": 1990})

    body = _detail(client, playlist["id"])
    ids = {t["id"] for t in body["tracks"]}
    assert ids == {library["tracks"]["aube"], library["tracks"]["brume"],
                   library["tracks"]["delta"], library["tracks"]["echo"]}
    assert body["playlist"]["track_count"] == 4


def test_year_range_rule(library, client):
    playlist = _create(client, "1995-2005", {"year_min": 1995, "year_max": 2005})

    body = _detail(client, playlist["id"])
    assert {t["id"] for t in body["tracks"]} == {
        library["tracks"]["brume"], library["tracks"]["cime"], library["tracks"]["echo"]}


def test_not_played_days_rule(library, client):
    playlist = _create(client, "Oubliées", {"not_played_days": 30})

    body = _detail(client, playlist["id"])
    ids = {t["id"] for t in body["tracks"]}
    assert ids == {library["tracks"]["aube"], library["tracks"]["delta"],
                   library["tracks"]["echo"], library["tracks"]["fable"]}
    # recently played tracks are excluded, never played ones are kept
    assert library["tracks"]["brume"] not in ids
    assert library["tracks"]["cime"] not in ids


def test_min_plays_and_max_duration_rules(library, client):
    played = _create(client, "Souvent écoutées", {"min_plays": 10})
    assert {t["id"] for t in _detail(client, played["id"])["tracks"]} == {
        library["tracks"]["aube"], library["tracks"]["cime"]}

    short = _create(client, "Courtes", {"max_duration": 200})
    assert {t["id"] for t in _detail(client, short["id"])["tracks"]} == {
        library["tracks"]["aube"], library["tracks"]["cime"], library["tracks"]["echo"]}


def test_empty_rules_return_every_track(library, client):
    playlist = _create(client, "Tout", {})

    assert playlist["track_count"] == 6
    assert len(_detail(client, playlist["id"])["tracks"]) == 6


def test_rule_without_match_returns_empty_list(library, client):
    gamma = library["artists"]["Gamma"]
    playlist = _create(client, "Gamma aimés", {"artists": [gamma], "liked": True})

    assert playlist["track_count"] == 0
    body = _detail(client, playlist["id"])
    assert body["tracks"] == []
    assert body["playlist"]["name"] == "Gamma aimés"


def test_tracks_added_later_appear_without_recalculation(library, app, client, tmp_path):
    beta = library["artists"]["Beta"]
    playlist = _create(client, "Beta seulement", {"artists": [beta]})
    assert [t["id"] for t in _detail(client, playlist["id"])["tracks"]] == [library["tracks"]["cime"]]

    new_id = add_track(app, tmp_path / "nouveau.m4a", "Nouveau", "Beta", "Second", year=2020)

    body = _detail(client, playlist["id"])
    assert new_id in {t["id"] for t in body["tracks"]}
    assert body["playlist"]["track_count"] == 2


def test_unknown_rule_refused_in_french(library, client):
    status, body = client.post("/api/smart-playlists",
                               {"name": "X", "rules": {"tempo": 120}})
    assert status == 422
    assert body["error"]["code"] == "unknown_rule"
    assert "inconnue" in body["error"]["message"]
    assert "tempo" in body["error"]["message"]


@pytest.mark.parametrize("rules", [
    "not an object",
    {"artists": "Alpha"},
    {"artists": []},
    {"artists": [True]},
    {"artists": [0]},
    {"decade": 1995},
    {"decade": 1700},
    {"year_min": "1990"},
    {"year_min": 2000, "year_max": 1990},
    {"liked": "yes"},
    {"min_plays": -1},
    {"min_plays": 2.5},
    {"not_played_days": 1.5},
    {"max_duration": 0},
])
def test_invalid_rules_refused_with_422(client, rules):
    status, body = client.post("/api/smart-playlists", {"name": "X", "rules": rules})
    assert status == 422
    assert body["error"]["message"]
    assert body["error"]["code"] in ("invalid_rule", "rules_required", "year_range")


def test_lifecycle_create_list_rename_rerule_delete(library, client):
    playlist = _create(client, "  Nuit  ", {"min_plays": 1})
    pid = playlist["id"]
    assert playlist["name"] == "Nuit"

    status, body = client.get("/api/smart-playlists")
    assert status == 200
    assert any(p["id"] == pid for p in body["items"])

    status, body = client.patch(f"/api/smart-playlists/{pid}",
                                {"name": "Nuit courte", "rules": {"max_duration": 200}})
    assert status == 200
    assert body["playlist"]["name"] == "Nuit courte"
    assert body["playlist"]["rules"] == {"max_duration": 200}
    assert body["playlist"]["track_count"] == 3

    status, body = client.patch(f"/api/smart-playlists/{pid}", {})
    assert status == 422

    assert client.delete(f"/api/smart-playlists/{pid}")[0] == 200
    assert client.get(f"/api/smart-playlists/{pid}")[0] == 404
    assert client.delete(f"/api/smart-playlists/{pid}")[0] == 404


def test_name_is_required(client):
    status, body = client.post("/api/smart-playlists", {"name": "   ", "rules": {}})
    assert status == 422
    assert body["error"]["code"] == "name_required"
