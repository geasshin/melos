"""Shared test fixtures: a throwaway app, a live HTTP server on a random port, audio files.

No test touches the network or the real library: the app runs with network=False,
background=False and a data dir under pytest's tmp_path.
"""
from __future__ import annotations

import http.client
import json
import shutil
import threading
from pathlib import Path

import pytest

from melos.config import Config
from melos.server import MelosApp, make_server

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def moved_to_trash(monkeypatch):
    """La corbeille du Mac est remplacée partout : aucun test ne déplace un vrai fichier au Finder.

    Le faux note les chemins reçus et fait ce que fait la corbeille, le fichier quitte son dossier :
    les tests qui vérifient qu'un fichier n'est plus là restent vrais. Un test qui veut surprendre
    l'appel redéfinit `melos.trash.move_to_trash` lui-même.
    """
    from melos import trash

    moved: list[str] = []

    def fake(path):
        moved.append(str(path))
        target = Path(path)
        if target.exists():
            target.unlink()

    monkeypatch.setattr(trash, "move_to_trash", fake)
    return moved


@pytest.fixture
def app(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", music_dir=tmp_path / "music", static_dir=ROOT / "static",
                 background=False, network=False, port=0)
    return MelosApp(cfg)


class Client:
    def __init__(self, port: int):
        self.port = port

    def request(self, method: str, path: str, body=None, headers=None, raw: bool = False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        data = None
        if body is not None:
            if isinstance(body, (bytes, str)):
                data = body.encode("utf-8") if isinstance(body, str) else body
            else:
                data = json.dumps(body).encode("utf-8")
                h.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=h)
        resp = conn.getresponse()
        payload = resp.read()
        headers_out = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
        if raw:
            return resp.status, headers_out, payload
        parsed = None
        if payload and headers_out.get("content-type", "").startswith("application/json"):
            parsed = json.loads(payload)
        return resp.status, parsed

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, body=body if body is not None else {}, **kw)

    def put(self, path, body=None, **kw):
        return self.request("PUT", path, body=body if body is not None else {}, **kw)

    def patch(self, path, body=None, **kw):
        return self.request("PATCH", path, body=body if body is not None else {}, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)


@pytest.fixture
def client(app):
    server = make_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    thread.start()
    try:
        yield Client(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def audio_dir(tmp_path):
    """A folder with fixture files: two albums (m4a+mp3, flac) and one unsupported opus."""
    d = tmp_path / "import"
    (d / "Les Fixtures" / "Premier Disque").mkdir(parents=True)
    (d / "Autre Groupe").mkdir(parents=True)
    shutil.copy(FIXTURES / "tone-a.m4a", d / "Les Fixtures" / "Premier Disque" / "01 Aube.m4a")
    shutil.copy(FIXTURES / "tone-b.mp3", d / "Les Fixtures" / "Premier Disque" / "02 Brume.mp3")
    shutil.copy(FIXTURES / "cover.jpg", d / "Les Fixtures" / "Premier Disque" / "cover.jpg")
    shutil.copy(FIXTURES / "tone-c.flac", d / "Autre Groupe" / "Cime.flac")
    shutil.copy(FIXTURES / "tone-d.opus", d / "Autre Groupe" / "Ignore.opus")
    return d


def add_track(app, path: Path, title: str, artist: str, album: str | None = None, **extra) -> int:
    """Insert a track row pointing at a real file, without the import machinery."""
    from melos.models import save_track, upsert_album, upsert_artist
    with app.db() as conn:
        artist_id = upsert_artist(conn, artist)
        album_id = upsert_album(conn, album, artist_id) if album else None
        fields = {"title": title, "artist_id": artist_id, "album_id": album_id, "path": str(path),
                  "size": path.stat().st_size if path.exists() else 0, "mime": "audio/mp4",
                  "duration": 3.0, "source": extra.pop("source", "import")}
        fields.update(extra)
        track_id, _ = save_track(conn, fields)
    return track_id
