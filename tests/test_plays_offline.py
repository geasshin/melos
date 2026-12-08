"""Une écoute faite pendant que le Mac ne répond pas arrive plus tard, et une seule fois (lot A4).

L’appareil garde l’écoute avec son heure réelle et un identifiant qu’il lui donne, puis l’envoie quand
le Mac revient, autant de fois qu’il le faut. Le Mac accepte l’heure fournie dans une fenêtre bornée
(trente jours en arrière, dix minutes en avant) et ne compte jamais deux fois le même identifiant :
c’est ce qui rend le renvoi sans danger, y compris quand la requête d’avant la coupure est traitée
au réveil en même temps que son renvoi.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from melos import models


def _track(app, title="Boréal"):
    with app.db() as conn:
        artist = models.upsert_artist(conn, "Artiste")
        album = models.upsert_album(conn, "Disque", artist, 2001)
        track_id, _ = models.save_track(conn, {"title": title, "artist_id": artist, "album_id": album,
                                               "path": f"/tmp/{title}.m4a", "managed": 0, "duration": 180})
    return track_id


def _iso(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _plays(app, track_id):
    with app.db() as conn:
        rows = conn.execute("SELECT played_at, client_id, seconds, completed FROM plays WHERE track_id = ?",
                            (track_id,)).fetchall()
        count, last = conn.execute("SELECT play_count, last_played_at FROM tracks WHERE id = ?",
                                   (track_id,)).fetchone()
    return [dict(r) for r in rows], count, last


def test_a_play_keeps_the_time_it_was_heard(app, client):
    track_id = _track(app)
    heard = datetime.now(timezone.utc) - timedelta(hours=3, minutes=7)
    status, body = client.post("/api/plays", {"track_id": track_id, "seconds": 31, "completed": False,
                                              "played_at": heard.isoformat(), "play_id": "a1b2c3d4e5f6"})
    assert status == 200 and body == {"ok": True, "duplicate": False}
    rows, count, last = _plays(app, track_id)
    assert rows == [{"played_at": heard.strftime("%Y-%m-%dT%H:%M:%SZ"), "client_id": "a1b2c3d4e5f6",
                     "seconds": 31.0, "completed": 0}]
    assert count == 1 and last == rows[0]["played_at"]


def test_the_same_play_sent_twice_counts_once(app, client):
    track_id = _track(app)
    body = {"track_id": track_id, "seconds": 180, "completed": True, "played_at": _iso(timedelta(minutes=-5)),
            "play_id": "rejouee-0001"}
    assert client.post("/api/plays", body) == (200, {"ok": True, "duplicate": False})
    assert client.post("/api/plays", body) == (200, {"ok": True, "duplicate": True})
    # Même identifiant, autre contenu : c’est toujours la même écoute, rien ne change.
    assert client.post("/api/plays", {**body, "seconds": 12})[1]["duplicate"] is True
    rows, count, _ = _plays(app, track_id)
    assert len(rows) == 1 and rows[0]["seconds"] == 180.0
    assert count == 1


def test_two_sends_at_the_same_moment_write_one_play(app, client):
    """Au réveil, la requête restée pendante et son renvoi arrivent ensemble."""
    track_id = _track(app)
    body = {"track_id": track_id, "seconds": 40, "played_at": _iso(timedelta(seconds=-50)), "play_id": "course-0001"}
    gate = threading.Barrier(4)
    answers = []

    def send():
        gate.wait()
        answers.append(client.post("/api/plays", body))

    threads = [threading.Thread(target=send) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(a[1]["duplicate"] for a in answers) == [False, True, True, True]
    rows, count, _ = _plays(app, track_id)
    assert len(rows) == 1 and count == 1


def test_plays_without_an_identifier_still_count_each_time(app, client):
    """L’ancien client (une version installée avant ce lot) n’envoie ni heure ni identifiant."""
    track_id = _track(app)
    before = datetime.now(timezone.utc).replace(microsecond=0)
    for _ in range(2):
        assert client.post("/api/plays", {"track_id": track_id, "seconds": 31})[0] == 200
    rows, count, _ = _plays(app, track_id)
    assert count == 2 and len(rows) == 2
    assert all(r["client_id"] is None for r in rows)
    assert all(r["played_at"] >= before.strftime("%Y-%m-%dT%H:%M:%SZ") for r in rows)


def test_a_late_play_does_not_move_the_last_play_back(app, client):
    track_id = _track(app)
    client.post("/api/plays", {"track_id": track_id, "seconds": 31, "play_id": "recente-0001"})
    _, _, last = _plays(app, track_id)
    client.post("/api/plays", {"track_id": track_id, "seconds": 31, "play_id": "ancienne-001",
                               "played_at": _iso(timedelta(days=-2))})
    rows, count, after = _plays(app, track_id)
    assert count == 2 and after == last
    assert min(r["played_at"] for r in rows) < last


def test_the_window_of_accepted_times(app, client):
    track_id = _track(app)
    ok = [timedelta(days=-29, hours=-23), timedelta(minutes=9)]
    refused = [timedelta(days=-30, minutes=-1), timedelta(minutes=11), timedelta(days=400)]
    for i, delta in enumerate(ok):
        status, body = client.post("/api/plays", {"track_id": track_id, "seconds": 31, "played_at": _iso(delta),
                                                  "play_id": f"fenetre-ok-{i}"})
        assert status == 200, (delta, body)
    for i, delta in enumerate(refused):
        status, body = client.post("/api/plays", {"track_id": track_id, "seconds": 31, "played_at": _iso(delta),
                                                  "play_id": f"fenetre-non-{i}"})
        assert status == 422 and body["error"]["code"] == "invalid_played_at", (delta, body)
    for bad in ("hier", "2026-12-08T10:00:00"):   # illisible, ou sans fuseau
        status, body = client.post("/api/plays", {"track_id": track_id, "seconds": 31, "played_at": bad})
        assert status == 422 and body["error"]["code"] == "invalid_played_at", (bad, body)
    _, count, _ = _plays(app, track_id)
    assert count == len(ok)


def test_an_unreadable_identifier_is_refused(app, client):
    track_id = _track(app)
    for bad in ("court", "a" * 65, "avec espace", 12345678, ["x" * 10]):
        status, body = client.post("/api/plays", {"track_id": track_id, "seconds": 31, "play_id": bad})
        assert status == 422 and body["error"]["code"] == "invalid", (bad, body)
    _, count, _ = _plays(app, track_id)
    assert count == 0
