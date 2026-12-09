"""Custom mixes: liked tracks of chosen artists, daily deterministic selection, fallback, routes."""
from __future__ import annotations

import itertools

import pytest

from conftest import add_track
from melos import custom_mixes
from melos.http import HttpError
from melos.models import name_key
from melos.scheduler import local_day

_COUNTER = itertools.count()


def _add(app, tmp_path, artist: str, title: str, liked: bool = False, played: int = 0) -> int:
    slug = name_key(artist).replace(" ", "-")
    path = tmp_path / f"{slug}-{next(_COUNTER)}.m4a"
    track_id = add_track(app, path, title, artist)
    with app.db() as conn:
        conn.execute(
            "UPDATE tracks SET liked = ?, liked_at = ?, play_count = ? WHERE id = ?",
            (1 if liked else 0, "2026-12-01T10:00:00Z" if liked else None, played, track_id),
        )
    return track_id


def _artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()[0])


def _track_ids(body: dict) -> list[int]:
    return [track["id"] for track in body["tracks"]]


# ---------------------------------------------------------------- creation and reading

def test_mix_contains_only_liked_tracks_of_chosen_artists(app, tmp_path):
    alpha = [_add(app, tmp_path, "Alpha", f"Alpha {i}", liked=True) for i in range(6)]
    bravo = [_add(app, tmp_path, "Bravo", f"Bravo {i}", liked=True) for i in range(4)]
    charlie = [_add(app, tmp_path, "Charlie", f"Charlie {i}", liked=True) for i in range(5)]
    alpha_id, bravo_id = _artist_id(app, "Alpha"), _artist_id(app, "Bravo")

    mix = custom_mixes.create(app, "Mes deux", [alpha_id, bravo_id])
    assert mix["name"] == "Mes deux"
    assert {a["id"] for a in mix["artists"]} == {alpha_id, bravo_id}
    assert mix["track_count"] == 10 and mix["duration"] > 0

    detail = custom_mixes.detail(app, mix["id"])
    ids = _track_ids(detail)
    assert sorted(ids) == sorted(alpha + bravo)
    assert not set(ids) & set(charlie)
    assert all(track["liked"] for track in detail["tracks"])
    assert all(track["artist_id"] in (alpha_id, bravo_id) for track in detail["tracks"])
    assert len(ids) == len(set(ids))

    listing = custom_mixes.list_mixes(app)
    assert listing["day"] == local_day()
    assert [item["id"] for item in listing["items"]] == [mix["id"]]
    assert listing["items"][0]["track_count"] == 10


def test_likes_added_later_join_the_mix_without_duplication(app, tmp_path):
    first = _add(app, tmp_path, "Alpha", "Déjà aimé", liked=True)
    alpha_id = _artist_id(app, "Alpha")
    mix = custom_mixes.create(app, "À jour", [alpha_id])
    assert _track_ids(custom_mixes.detail(app, mix["id"])) == [first]

    second = _add(app, tmp_path, "Alpha", "Aimé plus tard", liked=True)
    assert sorted(_track_ids(custom_mixes.detail(app, mix["id"]))) == sorted([first, second])

    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 0


# ---------------------------------------------------------------- daily determinism

def test_same_day_same_order_another_day_another_order(app, tmp_path):
    for i in range(8):
        _add(app, tmp_path, "Alpha", f"Alpha {i}", liked=True)
    for i in range(6):
        _add(app, tmp_path, "Bravo", f"Bravo {i}", liked=True)
    mix = custom_mixes.create(app, "Quotidien", [_artist_id(app, "Alpha"), _artist_id(app, "Bravo")])

    first = _track_ids(custom_mixes.tracks(app, mix["id"], "2026-12-06"))
    second = _track_ids(custom_mixes.tracks(app, mix["id"], "2026-12-06"))
    other_day = _track_ids(custom_mixes.tracks(app, mix["id"], "2026-12-07"))

    assert first == second
    assert sorted(first) == sorted(other_day)
    assert first != other_day

    same_day_a = _track_ids(custom_mixes.detail(app, mix["id"]))
    same_day_b = _track_ids(custom_mixes.detail(app, mix["id"]))
    assert same_day_a == same_day_b


# ---------------------------------------------------------------- likes seuls

def test_mix_holds_likes_only_never_played_tracks(app, tmp_path):
    liked = [_add(app, tmp_path, "Alpha", f"Alpha aimé {i}", liked=True) for i in range(2)]
    liked.append(_add(app, tmp_path, "Bravo", "Bravo aimé", liked=True))
    for i in range(3):
        _add(app, tmp_path, "Alpha", f"Alpha écouté {i}", played=3)
    _add(app, tmp_path, "Bravo", "Bravo écouté", played=1)

    mix = custom_mixes.create(app, "Peu de likes", [_artist_id(app, "Alpha"), _artist_id(app, "Bravo")])
    body = custom_mixes.tracks(app, mix["id"], "2026-12-06")

    ids = _track_ids(body)
    assert sorted(ids) == sorted(liked), "un morceau seulement écouté ne doit jamais entrer dans le mix"
    assert all(track["liked"] for track in body["tracks"])
    assert body["day"] == "2026-12-06"


def test_a_mix_without_any_like_is_empty_not_filled(app, tmp_path):
    _add(app, tmp_path, "Alpha", "Alpha écouté", played=9)
    mix = custom_mixes.create(app, "Rien aimé", [_artist_id(app, "Alpha")])
    assert custom_mixes.tracks(app, mix["id"], "2026-12-06")["tracks"] == []


def test_a_muted_track_leaves_the_custom_mix_and_its_count(client, app, tmp_path):
    """Audit du 9 décembre, constat 4 : un titre masqué ne se joue plus depuis un mix personnel, et le
    compteur ne le compte plus. Démasqué, il revient."""
    ids = [_add(app, tmp_path, "Alpha", f"Alpha {i}", liked=True) for i in range(5)]
    mix = custom_mixes.create(app, "Solo", [_artist_id(app, "Alpha")])
    assert mix["track_count"] == 5

    assert client.post(f"/api/tracks/{ids[0]}/mute", {"muted": True})[0] == 200
    detail = custom_mixes.detail(app, mix["id"])
    assert sorted(_track_ids(detail)) == sorted(ids[1:])
    assert detail["mix"]["track_count"] == 4

    assert client.post(f"/api/tracks/{ids[0]}/mute", {"muted": False})[0] == 200
    assert sorted(_track_ids(custom_mixes.detail(app, mix["id"]))) == sorted(ids)


# ---------------------------------------------------------------- rename, delete, validation

def test_rename_and_delete_remove_artist_links(app, tmp_path):
    _add(app, tmp_path, "Alpha", "Alpha 1", liked=True)
    mix = custom_mixes.create(app, "Avant", [_artist_id(app, "Alpha")])
    renamed = custom_mixes.rename(app, mix["id"], "Après")
    assert renamed["name"] == "Après" and renamed["track_count"] == 1

    custom_mixes.delete(app, mix["id"])
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM custom_mixes").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM custom_mix_artists").fetchone()[0] == 0

    with pytest.raises(HttpError) as excinfo:
        custom_mixes.detail(app, mix["id"])
    assert excinfo.value.status == 404 and excinfo.value.code == "custom_mix_not_found"


def test_create_refuses_bad_input(app, tmp_path):
    _add(app, tmp_path, "Alpha", "Alpha 1", liked=True)
    alpha_id = _artist_id(app, "Alpha")

    with pytest.raises(HttpError) as excinfo:
        custom_mixes.create(app, "Inconnu", [alpha_id, 999999])
    assert excinfo.value.status == 422 and excinfo.value.code == "artist_not_found"

    with pytest.raises(HttpError) as excinfo:
        custom_mixes.create(app, "   ", [alpha_id])
    assert excinfo.value.status == 422 and excinfo.value.code == "name_required"

    with pytest.raises(HttpError) as excinfo:
        custom_mixes.create(app, "Personne", [])
    assert excinfo.value.status == 422 and excinfo.value.code == "artist_required"

    with pytest.raises(HttpError) as excinfo:
        custom_mixes.create(app, "Pas une liste", alpha_id)
    assert excinfo.value.status == 422 and excinfo.value.code == "artist_ids_invalid"

    mix = custom_mixes.create(app, "x" * 80, [alpha_id])
    assert len(mix["name"]) == custom_mixes.MAX_NAME == 60
    assert len(custom_mixes.list_mixes(app)["items"]) == 1


# ---------------------------------------------------------------- routes

def test_custom_mix_routes(client, app, tmp_path):
    for i in range(6):
        _add(app, tmp_path, "Alpha", f"Alpha {i}", liked=True)
    for i in range(6):
        _add(app, tmp_path, "Bravo", f"Bravo {i}", liked=True)
    alpha_id, bravo_id = _artist_id(app, "Alpha"), _artist_id(app, "Bravo")

    status, body = client.get("/api/custom-mixes")
    assert status == 200 and body == {"day": local_day(), "items": []}

    status, body = client.post("/api/custom-mixes", {"name": "Deux", "artist_ids": [alpha_id, bravo_id]})
    assert status == 200
    mix = body["mix"]
    assert mix["track_count"] == 12
    mix_id = mix["id"]

    status, body = client.get("/api/custom-mixes")
    assert status == 200 and [item["id"] for item in body["items"]] == [mix_id]

    status, body = client.get(f"/api/custom-mixes/{mix_id}")
    assert status == 200 and body["mix"]["id"] == mix_id
    assert len(body["tracks"]) == 12
    assert {track["artist_id"] for track in body["tracks"]} == {alpha_id, bravo_id}
    assert all(track["liked"] for track in body["tracks"])

    status, body = client.patch(f"/api/custom-mixes/{mix_id}", {"name": "Renommé"})
    assert status == 200 and body["mix"]["name"] == "Renommé"

    status, body = client.post("/api/custom-mixes", {"name": "Inconnu", "artist_ids": [999999]})
    assert status == 422 and body["error"]["code"] == "artist_not_found"

    status, body = client.post("/api/custom-mixes", {"name": "", "artist_ids": [alpha_id]})
    assert status == 422 and body["error"]["code"] == "name_required"

    status, body = client.post("/api/custom-mixes", {"name": "Sans artiste"})
    assert status == 422 and body["error"]["code"] == "artist_ids_invalid"

    status, body = client.get("/api/custom-mixes/999999")
    assert status == 404 and body["error"]["code"] == "custom_mix_not_found"

    status, body = client.delete(f"/api/custom-mixes/{mix_id}")
    assert status == 200 and body == {"ok": True}
    status, body = client.get(f"/api/custom-mixes/{mix_id}")
    assert status == 404
