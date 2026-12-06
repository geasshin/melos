"""Historique d'écoute : ordre, doublons consécutifs, pagination et playlist d'une période.

Les écoutes passées sont datées à la main, pour que l'ordre attendu se lise dans le fichier.
La playlist de période est forcément relative à maintenant (fenêtre glissante), donc ses dates
sont calculées depuis `datetime.now(timezone.utc)`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest

from conftest import add_track

BASE = datetime(2026, 3, 1, 8, 0, tzinfo=timezone.utc)


def _ts(minutes: int) -> str:
    return (BASE + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now_ts(**kw) -> str:
    return (datetime.now(timezone.utc) - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%SZ")


def add_plays(app, rows) -> None:
    """rows: (track_id, played_at, seconds, completed)."""
    with app.db() as conn:
        conn.executemany(
            "INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, ?, ?)", rows)


@pytest.fixture()
def tracks(app, tmp_path):
    out = {}
    for key, title, artist, album, extra in (
            ("t1", "Aube", "Alpha", "Premier", {"cover": "abc123.jpg"}),
            ("t2", "Brume", "Alpha", "Premier", {}),
            ("t3", "Cime", "Beta", None, {}),
            ("t4", "Delta", "Gamma", None, {}),
            ("t5", "Écho", "Gamma", None, {})):
        out[key] = add_track(app, tmp_path / f"{key}.m4a", title, artist, album, **extra)
    return out


def test_empty_history(app, client):
    status, data = client.get("/api/history")
    assert status == 200
    assert data == {"items": [], "next_before": None}


def test_newest_first_and_enriched(app, client, tracks):
    add_plays(app, [
        (tracks["t1"], _ts(0), 120, 1),
        (tracks["t3"], _ts(10), 30, 0),
        (tracks["t2"], _ts(5), 90, 1),
    ])
    status, data = client.get("/api/history")
    assert status == 200
    items = data["items"]
    assert [i["track"]["title"] for i in items] == ["Cime", "Brume", "Aube"]
    assert [i["track"]["artist"] for i in items] == ["Beta", "Alpha", "Alpha"]
    assert items[0]["played_at"] == _ts(10)
    assert items[0]["seconds"] == 30.0
    assert items[0]["completed"] is False
    assert items[2]["completed"] is True
    # la pochette passe par le chemin partagé, jamais par le nom de fichier nu
    assert items[2]["track"]["cover"] == "/media/covers/abc123.jpg"
    assert items[2]["track"]["stream"] == f"/api/stream/{tracks['t1']}"
    assert data["next_before"] is None


def test_consecutive_same_track_collapses(app, client, tracks):
    add_plays(app, [
        (tracks["t1"], _ts(0), 60, 1),
        (tracks["t1"], _ts(1), 60, 1),
        (tracks["t2"], _ts(2), 60, 1),
        (tracks["t1"], _ts(3), 60, 0),
        (tracks["t1"], _ts(4), 60, 0),
        (tracks["t1"], _ts(5), 60, 0),
    ])
    _, data = client.get("/api/history")
    items = data["items"]
    # les trois dernières écoutes d'Aube ne font qu'une ligne, la plus récente
    assert [i["track"]["title"] for i in items] == ["Aube", "Brume", "Aube"]
    assert items[0]["played_at"] == _ts(5)
    assert items[2]["played_at"] == _ts(1)
    # une écoute d'Aube séparée par Brume reste une écoute distincte
    assert items[0]["completed"] is False


# ordre du plus récent au plus ancien ; t4, t2 et t1 se suivent, exprès
DESC = ["t1", "t2", "t3", "t1", "t2", "t4", "t4", "t5", "t1", "t2",
        "t2", "t3", "t4", "t5", "t1", "t1", "t2", "t3", "t4", "t5",
        "t1", "t2", "t3", "t4"]


def test_pagination_over_twenty_listens(app, client, tracks):
    count = len(DESC)
    rows = [(tracks[key], _ts(count - 1 - index), 60 + index, int(index % 2 == 0))
            for index, key in enumerate(DESC)]
    add_plays(app, rows)
    expected = [key for index, key in enumerate(DESC) if index == 0 or DESC[index - 1] != key]
    assert len(expected) == 21  # 24 écoutes, trois doublons consécutifs retirés

    by_id = {track_id: key for key, track_id in tracks.items()}
    collected: list[dict] = []
    before = None
    pages: list[int] = []
    while True:
        url = "/api/history?limit=6"
        if before:
            url += "&before=" + quote(before, safe="")
        status, data = client.get(url)
        assert status == 200
        pages.append(len(data["items"]))
        collected.extend(data["items"])
        before = data["next_before"]
        if before is None:
            break
    assert pages == [6, 6, 6, 3]
    # aucune écoute rendue deux fois, aucun morceau répété d'une page à l'autre
    assert len({item["id"] for item in collected}) == len(collected)
    assert [by_id[item["track"]["id"]] for item in collected] == expected
    played = [item["played_at"] for item in collected]
    assert played == sorted(played, reverse=True)
    assert all(a["track"]["id"] != b["track"]["id"] for a, b in zip(collected, collected[1:]))


def test_playlist_from_period(app, client, tracks):
    add_plays(app, [
        (tracks["t1"], _now_ts(days=10), 120, 1),
        (tracks["t2"], _now_ts(days=9), 90, 1),
        (tracks["t1"], _now_ts(days=8), 120, 1),   # rediffusion : un seul morceau dans la playlist
        (tracks["t3"], _now_ts(days=2), 30, 0),
        (tracks["t2"], _now_ts(days=1), 90, 1),
        (tracks["t4"], _now_ts(days=40), 60, 1),   # hors période
    ])
    status, data = client.post("/api/history/playlist", {"days": 30})
    assert status == 200
    assert data["created"] is True
    assert data["tracks"] == 3
    pid = data["playlist_id"]

    _, detail = client.get(f"/api/playlists/{pid}")
    assert detail["playlist"]["name"] == "Écoutes des 30 derniers jours"
    # ordre de première écoute, t4 (hors période) exclu
    assert [t["id"] for t in detail["tracks"]] == [tracks["t1"], tracks["t2"], tracks["t3"]]
    assert len({t["id"] for t in detail["tracks"]}) == 3

    # un second appel rend la même playlist au lieu d'en créer une deuxième
    status, again = client.post("/api/history/playlist", {"days": 30})
    assert status == 200
    assert again == {"playlist_id": pid, "created": False, "tracks": 3}
    _, listed = client.get("/api/playlists")
    assert [p["id"] for p in listed["items"] if p["name"] == "Écoutes des 30 derniers jours"] == [pid]


def test_playlist_name_is_honoured(app, client, tracks):
    add_plays(app, [(tracks["t3"], _now_ts(days=1), 30, 0)])
    status, data = client.post("/api/history/playlist", {"days": 7, "name": "Ma semaine"})
    assert status == 200
    _, detail = client.get(f"/api/playlists/{data['playlist_id']}")
    assert detail["playlist"]["name"] == "Ma semaine"
    assert [t["id"] for t in detail["tracks"]] == [tracks["t3"]]


def test_period_without_listen_is_422(app, client, tracks):
    add_plays(app, [(tracks["t1"], _now_ts(days=40), 120, 1)])
    status, data = client.post("/api/history/playlist", {"days": 30})
    assert status == 422
    assert data["error"]["code"] == "period_empty"
    assert "Aucune écoute" in data["error"]["message"]


def test_invalid_parameters_are_422(app, client):
    assert client.post("/api/history/playlist", {"days": 0})[0] == 422
    status, data = client.post("/api/history/playlist", {"days": "beaucoup"})
    assert status == 422
    assert data["error"]["code"] == "days_invalid"
    status, data = client.get("/api/history?limit=0")
    assert status == 422
    assert data["error"]["code"] == "limit_invalid"
    status, data = client.get("/api/history?before=nimportequoi")
    assert status == 422
    assert data["error"]["code"] == "before_invalid"
