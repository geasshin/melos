"""Musique gardée sur l’appareil : ce que le Mac en sait (tailles, témoin).

Le téléphone refuse un fichier dont la taille reçue n’est pas celle annoncée ici : la taille doit
donc être celle du fichier sur le disque, à l’octet, et `null` quand il manque. Le témoin dit, après
un effacement des données du site, ce que l’appareil avait gardé : il doit survivre à une relance
du serveur et s’effacer quand l’appareil n’a plus rien.
"""
from __future__ import annotations

from pathlib import Path

from melos import offline
from melos.server import MelosApp

from conftest import FIXTURES, add_track


def _file(tmp_path: Path, name: str, size: int) -> Path:
    p = tmp_path / f"{name}.m4a"
    p.write_bytes(b"\0" * size)
    return p


def test_sizes_are_the_bytes_on_disk_in_the_order_asked(app, client, tmp_path):
    a = add_track(app, _file(tmp_path, "a", 1234), "Alpha", "Artiste")
    b = add_track(app, _file(tmp_path, "b", 4321), "Bravo", "Artiste")
    status, body = client.post("/api/offline/tracks", {"ids": [b, 999, a, b]})
    assert status == 200
    assert [t["id"] for t in body["items"]] == [b, a]
    assert [t["size"] for t in body["items"]] == [4321, 1234]
    assert body["missing"] == [999]
    assert body["bytes"] == 5555
    # Le Track garde sa forme habituelle : même adresse de flux, la copie locale a le même identifiant.
    assert body["items"][0]["stream"] == f"/api/stream/{b}"


def test_a_missing_file_has_no_size_and_does_not_count(app, client, tmp_path):
    gone = _file(tmp_path, "gone", 500)
    tid = add_track(app, gone, "Parti", "Artiste")
    gone.unlink()
    status, body = client.post("/api/offline/tracks", {"ids": [tid]})
    assert status == 200
    assert body["items"][0]["size"] is None
    assert body["bytes"] == 0


def test_library_lists_only_liked_tracks_with_their_total(app, client, tmp_path):
    kept = add_track(app, _file(tmp_path, "k", 100), "Gardé", "Artiste")
    passing = add_track(app, _file(tmp_path, "p", 200), "De passage", "Artiste")
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0 WHERE id = ?", (passing,))
    status, body = client.get("/api/offline/library")
    assert status == 200
    assert [t["id"] for t in body["items"]] == [kept]
    assert body["bytes"] == 100


def test_ids_must_be_positive_integers(client):
    for bad in ("1,2", [True], [-3], ["4"], [1.5]):
        status, body = client.post("/api/offline/tracks", {"ids": bad})
        assert status == 422, bad
        assert body["error"]["code"] == "ids_invalid"


def test_the_witness_survives_a_restart_and_clears_when_empty(app, client, tmp_path):
    record = {"name": "iPhone", "track_count": 3, "bytes": 9000, "collections": [
        {"key": "album:4", "kind": "album", "id": 4, "name": "Discovery", "track_ids": [1, 2]},
        {"key": "selection", "kind": "selection", "id": None, "name": "Titres choisis", "track_ids": [3]},
    ]}
    status, body = client.put("/api/offline/device", record)
    assert status == 200 and body["device"]["track_count"] == 3
    # Un autre processus (une relance du serveur) lit le même dossier de données.
    again = MelosApp(app.config)
    stored = offline.device_record(again, "iPhone")
    assert stored["collections"][0]["track_ids"] == [1, 2]
    assert stored["collections"][1]["kind"] == "selection"
    status, body = client.get("/api/offline/device?name=iPad")
    assert status == 200 and body["device"] is None
    # Tout effacé sur l’appareil : le témoin disparaît, et rien ne sera annoncé perdu.
    status, body = client.put("/api/offline/device", {"name": "iPhone", "collections": [], "track_count": 0, "bytes": 0})
    assert status == 200 and body["device"] is None
    status, body = client.get("/api/offline/device?name=iPhone")
    assert body["device"] is None


def test_the_witness_refuses_an_unknown_kind_and_bad_counts(client):
    base = {"name": "iPhone", "track_count": 1, "bytes": 1}
    for bad in ({**base, "collections": "x"},
                {**base, "collections": [{"key": "a", "kind": "radio", "track_ids": []}]},
                {**base, "collections": [{"key": "a", "kind": "album", "track_ids": [0]}]},
                {**base, "collections": [], "track_count": -1}):
        status, body = client.put("/api/offline/device", bad)
        assert status == 422, bad
        assert body["error"]["code"] == "device_invalid"


def test_fixture_file_size_matches_stream_length(app, client):
    tid = add_track(app, FIXTURES / "tone-a.m4a", "Ton", "Artiste")
    _, body = client.post("/api/offline/tracks", {"ids": [tid]})
    status, headers, payload = client.request("GET", f"/api/stream/{tid}", raw=True)
    assert status == 200
    assert body["items"][0]["size"] == len(payload) == int(headers["content-length"])
