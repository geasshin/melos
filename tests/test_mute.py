"""Masquer un titre depuis son album (décision du 9 décembre 2026).

Masqué, un titre quitte les quatre mix et la découverte, et l’album le saute ; il reste dans la
bibliothèque, garde son fichier et se joue si on clique sa ligne.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone

from conftest import add_track
from melos import discoveries, mixes
from melos.models import name_key

_COUNTER = itertools.count()
DAY = "2026-12-08"


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _add(app, tmp_path, title: str, artist: str = "Artiste Maison", **extra) -> int:
    path = tmp_path / f"{name_key(artist).replace(' ', '-')}-{next(_COUNTER)}.m4a"
    path.write_bytes(b"\x00" * 32)  # la découverte ne propose qu’un fichier présent
    return add_track(app, path, title, artist, None, added_at=_ago(extra.pop("added_days", 3)), **extra)


def _mixes(app) -> list[dict]:
    return mixes.generate(app, DAY, force=True)


def _titles(app, mix: dict) -> list[str]:
    detail = mixes.mix_detail(app, mix["id"])
    return [t["title"] for t in detail["tracks"]]


# ---------------------------------------------------------------- la route

def test_mute_route_sets_and_clears_the_flag(client, app, tmp_path):
    track_id = _add(app, tmp_path, "Interlude")
    status, body = client.post(f"/api/tracks/{track_id}/mute", {"muted": True})
    assert status == 200
    assert body["track"]["muted"] is True

    status, body = client.get(f"/api/tracks/{track_id}")
    assert status == 200 and body["track"]["muted"] is True

    status, body = client.post(f"/api/tracks/{track_id}/mute", {"muted": False})
    assert status == 200 and body["track"]["muted"] is False


def test_mute_route_refuses_a_bad_payload_and_an_unknown_track(client, app, tmp_path):
    track_id = _add(app, tmp_path, "Interlude")
    status, body = client.post(f"/api/tracks/{track_id}/mute", {"muted": "oui"})
    assert status == 422 and body["error"]["code"] == "invalid_muted"
    status, body = client.post("/api/tracks/999999/mute", {"muted": True})
    assert status == 404 and body["error"]["code"] == "track_not_found"


# ---------------------------------------------------------------- les propositions

def test_a_muted_track_leaves_every_mix(client, app, tmp_path):
    played = _add(app, tmp_path, "Titre qui tourne")
    others = [_add(app, tmp_path, f"Autre {i}") for i in range(6)]
    with app.db() as conn:  # ce titre serait dans « En boucle » et dans la rotation
        conn.execute("UPDATE tracks SET play_count = 3, last_played_at = ? WHERE id = ?",
                     (_ago(2), played))

    before = {mix["kind"]: _titles(app, mix) for mix in _mixes(app)}
    assert any("Titre qui tourne" in titles for titles in before.values()), "le titre doit être proposé avant le masquage"

    client.post(f"/api/tracks/{played}/mute", {"muted": True})
    after = {mix["kind"]: _titles(app, mix) for mix in _mixes(app)}
    assert all("Titre qui tourne" not in titles for titles in after.values()), "un titre masqué ne doit plus être proposé"
    assert any(titles for titles in after.values()), "les autres titres restent proposés"
    assert any(any(f"Autre {i}" in titles for i in range(6)) for titles in after.values())


def test_a_muted_track_is_not_rediscovered(app, tmp_path):
    track_id = _add(app, tmp_path, "Titre écouté", added_days=20)
    with app.db() as conn:  # écouté deux fois, jamais aimé : la découverte le reprend
        conn.execute("UPDATE tracks SET play_count = 2, liked = 0 WHERE id = ?", (track_id,))
        artist_id = conn.execute("SELECT artist_id FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]
    seeds = [{"id": artist_id}]

    found = discoveries._rediscoveries(app, seeds, set(), set())
    assert [item["title"] for item in found] == ["Titre écouté"]

    with app.db() as conn:
        conn.execute("UPDATE tracks SET muted = 1 WHERE id = ?", (track_id,))
    assert discoveries._rediscoveries(app, seeds, set(), set()) == []


def test_a_discovery_already_in_the_library_says_it_is_muted(app, tmp_path):
    """Une découverte du mix devenue un titre de la bibliothèque porte son état : la ligne s’éteint
    et la lecture du mix la saute (static/js/views/mix.js)."""
    track_id = _add(app, tmp_path, "Entendu deux fois", artist="Artiste Lié")
    entry = {"title": "Entendu deux fois", "artist": "Artiste Lié", "isrc": None}
    with app.db() as conn:
        [before] = mixes._annotate(conn, [dict(entry)])
        conn.execute("UPDATE tracks SET muted = 1 WHERE id = ?", (track_id,))
        [after] = mixes._annotate(conn, [dict(entry)])
        [absent] = mixes._annotate(conn, [{"title": "Jamais entendu", "artist": "Artiste Lié", "isrc": None}])
    assert before["in_library"] == track_id and before["muted"] is False
    assert after["in_library"] == track_id and after["muted"] is True
    assert absent["in_library"] is None and absent["muted"] is None

