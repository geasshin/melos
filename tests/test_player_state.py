"""File d’attente persistée : sauvegarde, relecture, morceaux disparus et bornes.

La file vit dans la même ligne `player_state` que la reprise de lecture : elle survit donc à la
fermeture de l’application sans fichier ni mémoire de processus. Les morceaux supprimés depuis
la bibliothèque sont écartés à la lecture, sans erreur, et l’index reste sur un titre valide.
"""
from __future__ import annotations

import json

import pytest

from conftest import ROOT, add_track
from melos.config import Config
from melos.server import MelosApp


@pytest.fixture()
def tracks(app, tmp_path):
    return [
        add_track(app, tmp_path / f"q{i}.m4a", title, f"Artiste {i}")
        for i, title in enumerate(("Aube", "Brume", "Cime", "Delta"), start=1)
    ]


def test_empty_queue(client):
    status, data = client.get("/api/queue")
    assert status == 200
    assert data == {"track_ids": [], "index": 0, "updated_at": None}


def test_roundtrip_keeps_order_and_index(client, tracks):
    t1, t2, t3, t4 = tracks
    status, saved = client.put("/api/queue", {"track_ids": [t2, t4, t1], "index": 1})
    assert status == 200
    assert saved["track_ids"] == [t2, t4, t1]
    assert saved["index"] == 1
    assert saved["updated_at"]

    status, data = client.get("/api/queue")
    assert status == 200
    assert data == {"track_ids": [t2, t4, t1], "index": 1, "updated_at": saved["updated_at"]}
    assert set(data) == {"track_ids", "index", "updated_at"}


def test_queue_survives_a_restart(app, client, tracks, tmp_path):
    t1, t2, t3 = tracks[:3]
    assert client.put("/api/queue", {"track_ids": [t3, t1, t2], "index": 2})[0] == 200

    # Une nouvelle instance lit le même fichier SQLite : rien ne dépend de la mémoire du serveur.
    cfg = Config(data_dir=tmp_path / "data", music_dir=tmp_path / "music", static_dir=ROOT / "static",
                 background=False, network=False, port=0)
    reopened = MelosApp(cfg)
    with reopened.db() as conn:
        row = conn.execute("SELECT state, updated_at FROM player_state WHERE id = 1").fetchone()
    state = json.loads(row["state"])
    assert state["queue"] == [t3, t1, t2]
    assert state["index"] == 2
    assert row["updated_at"]


def test_missing_track_is_dropped_and_index_stays_on_current(app, client, tracks):
    t1, t2, t3, t4 = tracks
    assert client.put("/api/queue", {"track_ids": [t1, t2, t3, t4], "index": 2})[0] == 200
    with app.db() as conn:
        conn.execute("DELETE FROM tracks WHERE id = ?", (t2,))

    status, data = client.get("/api/queue")
    assert status == 200
    assert data["track_ids"] == [t1, t3, t4]
    assert data["index"] == 1  # toujours Cime, décalée d’un rang
    assert data["track_ids"][data["index"]] == t3


def test_missing_current_track_keeps_index_in_bounds(app, client, tracks):
    t1, t2, t3 = tracks[:3]
    assert client.put("/api/queue", {"track_ids": [t1, t2, t3], "index": 2})[0] == 200
    with app.db() as conn:
        conn.execute("DELETE FROM tracks WHERE id = ?", (t3,))

    status, data = client.get("/api/queue")
    assert status == 200
    assert data["track_ids"] == [t1, t2]
    assert data["index"] == 1


def test_missing_ids_are_dropped_when_saving(client, tracks):
    t1, t2 = tracks[:2]
    status, data = client.put("/api/queue", {"track_ids": [t1, 999_999, t2], "index": 1})
    assert status == 200
    assert data["track_ids"] == [t1, t2]
    assert data["index"] == 1
    assert data["track_ids"][data["index"]] == t2


def test_every_missing_track_leaves_an_empty_valid_queue(app, client, tracks):
    t1, t2 = tracks[:2]
    assert client.put("/api/queue", {"track_ids": [t1, t2], "index": 1})[0] == 200
    with app.db() as conn:
        conn.execute("DELETE FROM tracks WHERE id IN (?, ?)", (t1, t2))

    status, data = client.get("/api/queue")
    assert status == 200
    assert data["track_ids"] == []
    assert data["index"] == 0


@pytest.mark.parametrize("index", [-1, 3, 99])
def test_index_out_of_bounds_is_422(client, tracks, index):
    t1, t2, t3 = tracks[:3]
    status, data = client.put("/api/queue", {"track_ids": [t1, t2, t3], "index": index})
    assert status == 422
    assert data["error"]["code"] == "queue_index_invalid"
    assert "hors bornes" in data["error"]["message"]


def test_empty_queue_rejects_non_zero_index(client):
    status, data = client.put("/api/queue", {"track_ids": [], "index": 1})
    assert status == 422
    assert data["error"]["code"] == "queue_index_invalid"


def test_more_than_500_tracks_is_422(client):
    status, data = client.put("/api/queue", {"track_ids": list(range(1, 502)), "index": 0})
    assert status == 422
    assert data["error"]["code"] == "queue_too_long"
    assert "500" in data["error"]["message"]


def test_invalid_payloads_are_422(client, tracks):
    t1 = tracks[0]
    assert client.put("/api/queue", {"track_ids": str(t1)})[0] == 422
    assert client.put("/api/queue", {"index": 0})[0] == 422
    assert client.put("/api/queue", {"track_ids": [t1, "x"], "index": 0})[0] == 422
    assert client.put("/api/queue", {"track_ids": [t1], "index": "zéro"})[0] == 422


def test_queue_route_preserves_the_resume_position(client, tracks):
    t1, t2, t3 = tracks[:3]
    state = {"queue": [t1], "index": 0, "position": 42.5, "repeat": "all", "volume": 0.4}
    assert client.put("/api/player", state)[0] == 200
    assert client.put("/api/queue", {"track_ids": [t1, t2, t3], "index": 1})[0] == 200

    status, data = client.get("/api/player")
    assert status == 200
    assert data["state"]["queue"] == [t1, t2, t3]
    assert data["state"]["index"] == 1
    assert data["state"]["position"] == pytest.approx(42.5)
    assert data["state"]["repeat"] == "all"
    assert data["state"]["volume"] == pytest.approx(0.4)
