"""Core: server, Range streaming, static files, origin guard, playlists, player state, remux."""
from __future__ import annotations

import shutil

import pytest

from conftest import FIXTURES, add_track
from melos import audio, playlists
from melos.models import delete_track, get_track, name_key


def test_health(client):
    status, body = client.get("/api/health")
    assert status == 200 and body["ok"] is True and body["app"] == "Melos"


def test_unknown_route_is_json_404(client):
    status, body = client.get("/api/nope")
    assert status == 404 and body["error"]["code"] == "not_found"


def test_method_not_allowed(client):
    status, body = client.request("PATCH", "/api/health", body={})
    assert status == 405


def _track(app, tmp_path):
    f = tmp_path / "a.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", f)
    return add_track(app, f, "Aube", "Les Fixtures", "Premier Disque"), f


def test_stream_full_and_ranges(app, client, tmp_path):
    tid, f = _track(app, tmp_path)
    size = f.stat().st_size
    status, headers, data = client.get(f"/api/stream/{tid}", raw=True)
    assert status == 200 and len(data) == size
    assert headers["accept-ranges"] == "bytes" and headers["content-type"] == "audio/mp4"

    status, headers, data = client.get(f"/api/stream/{tid}", headers={"Range": "bytes=0-99"}, raw=True)
    assert status == 206 and len(data) == 100
    assert headers["content-range"] == f"bytes 0-99/{size}"
    assert data == f.read_bytes()[:100]

    status, headers, data = client.get(f"/api/stream/{tid}", headers={"Range": "bytes=-10"}, raw=True)
    assert status == 206 and data == f.read_bytes()[-10:]

    status, headers, data = client.get(f"/api/stream/{tid}", headers={"Range": f"bytes=100-"}, raw=True)
    assert status == 206 and len(data) == size - 100

    status, headers, _ = client.get(f"/api/stream/{tid}", headers={"Range": f"bytes={size + 10}-"}, raw=True)
    assert status == 416 and headers["content-range"] == f"bytes */{size}"

    status, headers, data = client.request("HEAD", f"/api/stream/{tid}", raw=True)
    assert status == 200 and data == b"" and headers["content-length"] == str(size)


def test_stream_missing_file(app, client, tmp_path):
    tid, f = _track(app, tmp_path)
    f.unlink()
    status, body = client.get(f"/api/stream/{tid}")
    assert status == 404 and body["error"]["code"] == "file_missing"


def test_static_index_and_traversal(client):
    status, headers, data = client.get("/", raw=True)
    assert status == 200 and headers["content-type"].startswith("text/html") and b"Melos" in data
    status, _, _ = client.get("/../melos/db.py", raw=True)
    assert status == 404


def test_writes_from_another_site_are_refused_and_reads_pass(client):
    """Le garde d’origine : une page d’un autre site ne peut pas écrire dans la bibliothèque.

    Le serveur n’a pas de mot de passe : sans ce refus, un site visité par hasard pourrait créer,
    renommer ou supprimer une playlist depuis le navigateur. Une lecture reste permise, et une
    requête sans Origin (curl, l’app macOS) passe : c’est ce qui distingue un client d’une page.
    """
    foreign = {"Origin": "http://evil.example"}
    # Une lecture passe, même depuis une origine étrangère : le garde ne vise que les écritures.
    assert client.get("/api/health", headers=foreign)[0] == 200
    # Une écriture sans Origin passe : curl et l’app macOS n’en envoient pas.
    status, body = client.post("/api/playlists", {"name": "Route"})
    assert status == 200
    pid = body["playlist"]["id"]
    # Les quatre méthodes d’écriture sont refusées avant d’atteindre leur route.
    for method, path, payload in (("POST", "/api/playlists", {"name": "Intruse"}),
                                  ("PUT", "/api/queue", {"track_ids": []}),
                                  ("PATCH", f"/api/playlists/{pid}", {"name": "Renommée"}),
                                  ("DELETE", f"/api/playlists/{pid}", None)):
        status, body = client.request(method, path, body=payload, headers=foreign)
        assert status == 403 and body["error"]["code"] == "bad_origin", (method, body)
    # Rien n’est passé : la playlist existe toujours sous son nom.
    status, body = client.get(f"/api/playlists/{pid}")
    assert status == 200 and body["playlist"]["name"] == "Route"
    # Même sanction pour une page qui se déclare cross-site sans Origin, et pour Origin « null ».
    assert client.post("/api/playlists", {"name": "X"},
                       headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert client.post("/api/playlists", {"name": "X"}, headers={"Origin": "null"})[0] == 403


def test_a_same_origin_write_passes(client):
    status, body = client.post("/api/playlists", {"name": "X"},
                               headers={"Origin": f"http://127.0.0.1:{client.port}",
                                        "Host": f"127.0.0.1:{client.port}"})
    assert status == 200


def test_playlist_lifecycle(app, client, tmp_path):
    ids = []
    for i in range(3):
        f = tmp_path / f"t{i}.m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", f)
        ids.append(add_track(app, f, f"T{i}", "Artiste"))
    status, body = client.post("/api/playlists", {"name": "  Route  ", "track_ids": ids[:2]})
    pid = body["playlist"]["id"]
    assert body["playlist"]["name"] == "Route" and body["playlist"]["track_count"] == 2
    status, body = client.post(f"/api/playlists/{pid}/tracks", {"track_ids": [ids[1], ids[2]]})
    assert body["added"] == 1
    status, body = client.put(f"/api/playlists/{pid}/order", {"track_ids": [ids[2], ids[0], ids[1]]})
    assert status == 200
    status, body = client.get(f"/api/playlists/{pid}")
    assert [t["id"] for t in body["tracks"]] == [ids[2], ids[0], ids[1]]
    status, body = client.put(f"/api/playlists/{pid}/order", {"track_ids": [ids[2], ids[0]]})
    assert status == 422
    status, body = client.patch(f"/api/playlists/{pid}", {"name": "Nuit"})
    assert body["playlist"]["name"] == "Nuit"
    status, body = client.delete(f"/api/playlists/{pid}/tracks/{ids[0]}")
    assert body["removed"] is True
    status, body = client.get(f"/api/playlists/{pid}")
    assert [t["id"] for t in body["tracks"]] == [ids[2], ids[1]]
    status, body = client.delete(f"/api/playlists/{pid}")
    assert status == 200
    status, body = client.get(f"/api/playlists/{pid}")
    assert status == 404


def test_radar_playlist_is_locked(client):
    status, body = client.get("/api/playlists")
    radar = [p for p in body["items"] if p["kind"] == "radar"][0]
    assert radar["editable"] is False
    assert client.patch(f"/api/playlists/{radar['id']}", {"name": "X"})[0] == 409
    assert client.delete(f"/api/playlists/{radar['id']}")[0] == 409


def test_player_state_roundtrip(app, client, tmp_path):
    tid, f = _track(app, tmp_path)
    state = {"queue": [tid, 999], "index": 0, "position": 42.5, "shuffle": True, "repeat": "all",
             "volume": 0.6, "context": {"type": "album", "id": 1, "name": "Premier Disque"}}
    assert client.put("/api/player", state)[0] == 200
    status, body = client.get("/api/player")
    assert body["state"]["queue"] == [tid]  # unknown id dropped
    assert body["state"]["position"] == 42.5 and body["state"]["repeat"] == "all"
    assert body["tracks"][0]["title"] == "Aube"


def test_plays_update_counters(app, client, tmp_path):
    tid, f = _track(app, tmp_path)
    assert client.post("/api/plays", {"track_id": tid, "seconds": 31, "completed": False})[0] == 200
    with app.db() as conn:
        t = get_track(conn, tid)
    assert t["play_count"] == 1 and t["last_played_at"]


def test_delete_guard(app, tmp_path):
    outside = tmp_path / "elsewhere.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", outside)
    tid = add_track(app, outside, "Dehors", "X")
    with app.db() as conn:
        res = delete_track(conn, tid, app.music_dir(), delete_file=True)
    assert res == {"deleted": True, "file_deleted": False} and outside.exists()

    inside = app.music_dir() / "dedans.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", inside)
    tid = add_track(app, inside, "Dedans", "X")
    with app.db() as conn:
        res = delete_track(conn, tid, app.music_dir(), delete_file=True)
    assert res["file_deleted"] is True and not inside.exists()


def test_name_key():
    assert name_key("Beyoncé") == name_key("BEYONCE") == "beyonce"
    assert name_key("Simon & Garfunkel") == "simon and garfunkel"


def test_remux_fragmented(tmp_path):
    f = tmp_path / "frag.m4a"
    shutil.copy(FIXTURES / "tone-frag.m4a", f)
    assert audio.is_fragmented_mp4(f)
    tool = audio.ensure_standard_m4a(f, ffmpeg=None)  # avconvert, always present on macOS
    assert tool == "avconvert" and not audio.is_fragmented_mp4(f)
    assert audio.ensure_standard_m4a(f) is None


def test_static_index_has_no_server_paths(client):
    status, headers, data = client.get("/", raw=True)
    assert b"/Users/" not in data
