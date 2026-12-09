"""Library: folder import, covers, albums/artists, sorts, likes, deletion, search, folder browser."""
from __future__ import annotations

import os
import shutil
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from conftest import FIXTURES, add_track

from melos import db as _db_module, models
from melos.models import image_proxy_url
from melos import availability, library
from melos.http import HttpError
from melos.tags import write_m4a_tags


def _copy(directory: Path, name: str, source: str = "tone-a.m4a") -> Path:
    target = directory / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / source, target)
    return target


def _rows(app, query: str, params=()):
    with app.db() as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def _artist_names(app) -> set[str]:
    return {r["name"] for r in _rows(app, "SELECT name FROM artists")}


def _album_titles(app) -> set[str]:
    return {r["title"] for r in _rows(app, "SELECT title FROM albums")}


def _wait_import(client, timeout: float = 20.0) -> dict | None:
    """Attend la fin du job d'import et rend son état."""
    deadline = time.time() + timeout
    job = None
    while time.time() < deadline:
        _, body = client.get("/api/library/import")
        job = body["job"]
        if job and job["status"] in ("done", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"import did not finish: {job}")


# ---------------------------------------------------------------- import

def test_import_fixture_folder(app, audio_dir):
    result = library.import_folder(app, str(audio_dir))
    assert result["status"] == "done"
    assert result["scanned"] == 4
    assert result["imported"] == 3
    assert result["updated"] == 0
    assert result["unchanged"] == 0
    assert result["skipped_unsupported"] == 1
    assert result["errors"] == []
    assert _album_titles(app) == {"Premier Disque", "Second Disque"}
    assert _artist_names(app) == {"Les Fixtures", "Autre Groupe"}
    tracks = {r["title"]: r for r in _rows(app, "SELECT * FROM tracks")}
    assert set(tracks) == {"Aube", "Brume", "Cime"}
    assert all(t["source"] == "import" and t["managed"] == 0 for t in tracks.values())
    assert tracks["Aube"]["artist_credit"] == "Les Fixtures"
    assert tracks["Aube"]["mime"] == "audio/mp4"
    assert tracks["Cime"]["mime"] == "audio/flac"
    albums = {r["title"]: r for r in _rows(app, "SELECT * FROM albums")}
    assert albums["Premier Disque"]["cover"]
    assert tracks["Aube"]["cover"]
    # Never moved, renamed or modified.
    assert (audio_dir / "Les Fixtures" / "Premier Disque" / "01 Aube.m4a").exists()


def test_reimport_is_unchanged(app, audio_dir):
    library.import_folder(app, str(audio_dir))
    result = library.import_folder(app, str(audio_dir))
    assert result["unchanged"] == 3
    assert result["imported"] == 0 and result["updated"] == 0
    assert result["skipped_unsupported"] == 1


def test_import_accepts_expanduser_and_rejects_bad_path(app, audio_dir, monkeypatch):
    monkeypatch.setenv("HOME", str(audio_dir.parent))
    expanded = "~/import"
    assert Path(expanded).expanduser() == audio_dir
    result = library.import_folder(app, expanded)
    assert result["imported"] == 3
    with pytest.raises(HttpError) as exc:
        library.import_folder(app, str(audio_dir / "missing"))
    assert exc.value.status == 422 and exc.value.code == "path_invalid"


def test_retag_relinks_track(app, audio_dir):
    library.import_folder(app, str(audio_dir))
    before = {r["title"]: r["id"] for r in _rows(app, "SELECT id, title FROM tracks")}["Aube"]
    path = audio_dir / "Les Fixtures" / "Premier Disque" / "01 Aube.m4a"
    write_m4a_tags(path, title="Aube II", artist="Les Fixtures", album="Troisième Disque",
                   album_artist="Les Fixtures", track_no=1, year=2025)
    stat = path.stat()
    os.utime(path, (stat.st_atime + 60, stat.st_mtime + 60))

    result = library.import_folder(app, str(audio_dir))
    assert result["updated"] == 1
    assert result["imported"] == 0 and result["unchanged"] == 2
    row = _rows(app, "SELECT t.id, t.title, t.album_id, al.title AS album FROM tracks t "
                     "LEFT JOIN albums al ON al.id = t.album_id WHERE t.path = ?", (str(path),))[0]
    assert row["id"] == before
    assert row["title"] == "Aube II" and row["album"] == "Troisième Disque"
    assert "Troisième Disque" in _album_titles(app)
    assert "Premier Disque" in _album_titles(app)  # Brume is still there


def test_featured_artist_is_split_but_ampersand_is_not(app, tmp_path):
    folder = tmp_path / "imports"
    folder.mkdir()
    feat = _copy(folder, "feat.m4a")
    write_m4a_tags(feat, title="Duo", artist="A feat. B", album="Album A", album_artist="A")
    simon = _copy(folder, "simon.m4a")
    write_m4a_tags(simon, title="The Boxer", artist="Simon & Garfunkel")

    library.import_folder(app, str(folder))
    names = _artist_names(app)
    assert "A" in names and "Simon & Garfunkel" in names
    assert "B" not in names and "A feat. B" not in names
    feat_row = _rows(app, "SELECT t.artist_credit, ar.name AS artist FROM tracks t "
                          "JOIN artists ar ON ar.id = t.artist_id WHERE t.title = 'Duo'")[0]
    assert feat_row == {"artist_credit": "A feat. B", "artist": "A"}
    simon_row = _rows(app, "SELECT ar.name AS artist FROM tracks t "
                           "JOIN artists ar ON ar.id = t.artist_id WHERE t.title = 'The Boxer'")[0]
    assert simon_row["artist"] == "Simon & Garfunkel"


def test_compilation_keeps_album_under_album_artist(app, client, tmp_path):
    folder = tmp_path / "compilation"
    folder.mkdir()
    one = _copy(folder, "one.m4a")
    write_m4a_tags(one, title="Un", artist="Artiste A", album="Compilation", album_artist="Various Artists")
    two = _copy(folder, "two.m4a")
    write_m4a_tags(two, title="Deux", artist="Artiste B", album="Compilation", album_artist="Various Artists")

    library.import_folder(app, str(folder))
    rows = _rows(app, "SELECT t.title, ar.name AS artist FROM tracks t "
                      "JOIN artists ar ON ar.id = t.artist_id ORDER BY t.title")
    assert [(r["title"], r["artist"]) for r in rows] == [("Deux", "Artiste B"), ("Un", "Artiste A")]
    albums = _rows(app, "SELECT al.title, ar.name AS artist FROM albums al "
                        "JOIN artists ar ON ar.id = al.artist_id")
    assert albums == [{"title": "Compilation", "artist": "Various Artists"}]

    _, body = client.get("/api/albums")
    album_id = body["items"][0]["id"]
    _, body = client.get(f"/api/albums/{album_id}")
    assert {t["artist"] for t in body["tracks"]} == {"Artiste A", "Artiste B"}


def test_filename_fallback(app, tmp_path):
    folder = tmp_path / "imports"
    folder.mkdir()
    shutil.copy(FIXTURES / "tone-frag.m4a", folder / "07 Artiste - Titre.m4a")
    shutil.copy(FIXTURES / "tone-frag.m4a", folder / "02 Simple.m4a")
    result = library.import_folder(app, str(folder))
    assert result["imported"] == 2
    rows = {r["title"]: r["artist"] for r in _rows(
        app, "SELECT t.title, ar.name AS artist FROM tracks t JOIN artists ar ON ar.id = t.artist_id")}
    assert rows == {"Titre": "Artiste", "Simple": "Artiste inconnu"}


# ---------------------------------------------------------------- listing

def _seed_sorts(app, tmp_path) -> dict[str, int]:
    specs = [
        ("bêta", "Zed", "B Album", 2, None),
        ("Alpha", "Zed", "B Album", 1, None),
        ("Gamma", "Amy", "A Album", 1, 2),
        ("Écho", "Amy", None, None, None),
    ]
    ids: dict[str, int] = {}
    for index, (title, artist, album, track_no, disc_no) in enumerate(specs):
        path = tmp_path / f"sort{index}.m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", path)
        extra = {}
        if track_no is not None:
            extra["track_no"] = track_no
        if disc_no is not None:
            extra["disc_no"] = disc_no
        ids[title] = add_track(app, path, title, artist, album=album, **extra)
    return ids


def test_tracks_sorts_order_and_paging(app, client, tmp_path):
    ids = _seed_sorts(app, tmp_path)

    status, body = client.get("/api/tracks?sort=title")
    assert status == 200 and body["total"] == 4
    assert [t["title"] for t in body["items"]] == ["Alpha", "bêta", "Écho", "Gamma"]

    _, body = client.get("/api/tracks?sort=title&order=desc")
    assert [t["title"] for t in body["items"]] == ["Gamma", "Écho", "bêta", "Alpha"]

    _, body = client.get("/api/tracks?sort=artist")
    assert [t["title"] for t in body["items"]] == ["Écho", "Gamma", "Alpha", "bêta"]

    _, body = client.get("/api/tracks?sort=album")
    assert [t["title"] for t in body["items"]] == ["Écho", "Gamma", "Alpha", "bêta"]

    _, body = client.get("/api/tracks?sort=added")
    assert [t["id"] for t in body["items"]] == [ids["Écho"], ids["Gamma"], ids["Alpha"], ids["bêta"]]

    _, body = client.get("/api/tracks?sort=added&order=asc")
    assert [t["id"] for t in body["items"]] == [ids["bêta"], ids["Alpha"], ids["Gamma"], ids["Écho"]]

    _, body = client.get("/api/tracks?sort=title&limit=2&offset=1")
    assert body["total"] == 4 and [t["title"] for t in body["items"]] == ["bêta", "Écho"]

    with app.db() as conn:
        conn.execute("UPDATE tracks SET play_count = 5 WHERE id = ?", (ids["Alpha"],))
        conn.execute("UPDATE tracks SET play_count = 9 WHERE id = ?", (ids["Gamma"],))
    _, body = client.get("/api/tracks?sort=plays")
    assert [t["title"] for t in body["items"]][:2] == ["Gamma", "Alpha"]

    _, body = client.get("/api/tracks?q=echo")
    assert [t["title"] for t in body["items"]] == ["Écho"]
    _, body = client.get("/api/tracks?q=amy")
    assert body["total"] == 2

    status, body = client.get("/api/tracks/99999")
    assert status == 404 and body["error"]["code"] == "track_not_found"


def test_album_and_artist_views(app, client, audio_dir, tmp_path):
    library.import_folder(app, str(audio_dir))

    status, body = client.get("/api/albums")
    assert status == 200 and len(body["items"]) == 2
    by_title = {a["title"]: a for a in body["items"]}
    premier = by_title["Premier Disque"]
    assert premier["track_count"] == 2 and premier["cover"] and premier["year"] == 2024
    assert premier["duration"] > 0

    _, body = client.get("/api/albums?sort=year")
    assert [a["title"] for a in body["items"]] == ["Premier Disque", "Second Disque"]

    status, body = client.get(f"/api/albums/{premier['id']}")
    assert status == 200 and body["album"]["id"] == premier["id"]
    assert [t["title"] for t in body["tracks"]] == ["Aube", "Brume"]
    assert [t["track_no"] for t in body["tracks"]] == [1, 2]

    status, body = client.get("/api/albums/99999")
    assert status == 404 and body["error"]["code"] == "album_not_found"

    status, body = client.get("/api/artists")
    assert status == 200 and {a["name"] for a in body["items"]} == {"Les Fixtures", "Autre Groupe"}
    fixtures = [a for a in body["items"] if a["name"] == "Les Fixtures"][0]
    assert fixtures["track_count"] == 2 and fixtures["album_count"] == 1
    assert fixtures["liked"] is False and fixtures["deezer_id"] is None

    solo = tmp_path / "solo.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", solo)
    add_track(app, solo, "Solo", "Les Fixtures")

    status, body = client.get(f"/api/artists/{fixtures['id']}")
    assert status == 200 and body["artist"]["name"] == "Les Fixtures"
    assert body["track_count"] == 3
    assert len(body["top_tracks"]) == 3 and body["top_tracks"][0]["title"] == "Solo"
    assert [a["title"] for a in body["albums"]] == ["Premier Disque"]
    assert [t["title"] for t in body["singles"]] == ["Solo"]
    assert body["artist"]["liked"] is False and "follow" not in body

    with app.db() as conn:
        conn.execute("UPDATE artists SET liked = 1, liked_at = '2026-01-01T00:00:00Z' WHERE id = ?",
                     (fixtures["id"],))
    _, body = client.get(f"/api/artists/{fixtures['id']}")
    assert body["artist"]["liked"] is True and body["artist"]["liked_at"] == "2026-01-01T00:00:00Z"

    status, body = client.get("/api/artists/99999")
    assert status == 404 and body["error"]["code"] == "artist_not_found"


def test_the_library_shows_only_liked_tracks(app, client, tmp_path):
    """Un titre non aimé reste dans son album et sur sa fiche, mais sort des listes et de la recherche."""
    liked_path = tmp_path / "aime.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", liked_path)
    add_track(app, liked_path, "Aimé", "Nuit", "Disque")                 # importé : aimé
    passing_path = tmp_path / "passage.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", passing_path)
    add_track(app, passing_path, "Passage", "Nuit", "Disque", source="search")
    forgotten_path = tmp_path / "oublie.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", forgotten_path)
    add_track(app, forgotten_path, "Oublié", "Autre", "Sépare", source="search")

    status, body = client.get("/api/tracks")
    assert status == 200 and body["total"] == 1
    assert [t["title"] for t in body["items"]] == ["Aimé"]

    status, body = client.get("/api/tracks?q=passage")
    assert status == 200 and body == {"items": [], "total": 0}

    # Aimer un titre n'ajoute plus son album à la bibliothèque : l'album s'aime pour lui-même.
    status, body = client.get("/api/albums")
    assert status == 200 and body["items"] == []

    album_id = _album_id(app, "Disque")
    status, body = client.post(f"/api/albums/{album_id}/like", {"liked": True})
    assert status == 200 and body["album"]["liked"] is True
    status, body = client.get("/api/albums")
    assert status == 200 and [a["title"] for a in body["items"]] == ["Disque"]
    # L'album aimé compte ses deux titres, aimés ou non : il se lit entier.
    assert body["items"][0]["track_count"] == 2

    status, body = client.get("/api/artists")
    assert status == 200 and [a["name"] for a in body["items"]] == ["Nuit"]
    assert body["items"][0]["track_count"] == 1 and body["items"][0]["album_count"] == 1
    artist_id = body["items"][0]["id"]

    status, body = client.get("/api/search/local?q=passage")
    assert status == 200 and body == {"tracks": [], "albums": [], "artists": [], "playlists": []}
    status, body = client.get("/api/search/local?q=separe")
    assert status == 200 and body["albums"] == [] and body["artists"] == []

    # Les deux titres sont là, chacun avec son like : rien ne disparaît de l'album ni de la fiche.
    status, body = client.get(f"/api/albums/{album_id}")
    assert status == 200
    assert [t["title"] for t in body["tracks"]] == ["Aimé", "Passage"]
    assert [t["liked"] for t in body["tracks"]] == [True, False]

    status, body = client.get(f"/api/artists/{artist_id}")
    assert status == 200 and body["track_count"] == 2
    assert {t["title"] for t in body["top_tracks"]} == {"Aimé", "Passage"}


def test_open_an_artist_without_any_track(app, client):
    picture = "https://cdn-images.deezer.com/27.jpg"
    status, body = client.post("/api/artists/open", {"deezer_id": 27, "name": "Daft Punk", "picture": picture})
    assert status == 200 and isinstance(body["artist_id"], int)
    artist_id = body["artist_id"]

    status, body = client.get(f"/api/artists/{artist_id}")
    assert status == 200
    assert body["artist"]["name"] == "Daft Punk" and body["artist"]["deezer_id"] == 27
    assert body["artist"]["image"].startswith("/api/image?u=")
    assert body["track_count"] == 0 and body["top_tracks"] == []
    assert body["albums"] == [] and body["singles"] == [] and body["artist"]["liked"] is False

    # La liste de la bibliothèque ne montre pas un artiste ouvert sans titre aimé ni cœur…
    status, body = client.get("/api/artists")
    assert status == 200 and body["items"] == []
    # … mais elle montre celui qu’on a aimé, même sans aucun titre (schéma 16), et le retire avec
    # son cœur.
    status, _ = client.post(f"/api/artists/{artist_id}/like", {"liked": True})
    assert status == 200
    status, body = client.get("/api/artists")
    assert [(a["id"], a["liked"], a["track_count"]) for a in body["items"]] == [(artist_id, True, 0)]
    for sort in ("name", "tracks", "added"):
        _, body = client.get(f"/api/artists?sort={sort}")
        assert [a["id"] for a in body["items"]] == [artist_id], sort
    _, body = client.get("/api/search/local?q=daft")
    assert [a["id"] for a in body["artists"]] == [artist_id]
    status, _ = client.post(f"/api/artists/{artist_id}/like", {"liked": False})
    _, body = client.get("/api/artists")
    assert body["items"] == []

    # Rouvrir le même artiste, même avec un autre nom, rend la même ligne.
    status, body = client.post("/api/artists/open", {"deezer_id": 27, "name": "Daft Punk FR"})
    assert body["artist_id"] == artist_id
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM artists").fetchone()[0] == 1


def test_open_completes_an_artist_already_in_the_library(app, client, tmp_path):
    add_track(app, tmp_path / "one.m4a", "One More Time", "Daft Punk", "Discovery")
    with app.db() as conn:
        local_id = int(conn.execute("SELECT id FROM artists WHERE name_key = 'daft punk'").fetchone()[0])

    status, body = client.post("/api/artists/open", {"deezer_id": 27, "name": "daft punk",
                                                     "picture": "https://cdn/27.jpg"})
    assert status == 200 and body["artist_id"] == local_id
    with app.db() as conn:
        row = conn.execute("SELECT deezer_id, image_url FROM artists WHERE id = ?", (local_id,)).fetchone()
    assert row["deezer_id"] == 27 and row["image_url"] == "https://cdn/27.jpg"

    # Ce qui est déjà là n'est pas remplacé.
    status, body = client.post("/api/artists/open", {"deezer_id": 99, "name": "Daft Punk",
                                                     "picture": "https://cdn/99.jpg"})
    assert body["artist_id"] == local_id
    with app.db() as conn:
        row = conn.execute("SELECT deezer_id, image_url FROM artists WHERE id = ?", (local_id,)).fetchone()
    assert row["deezer_id"] == 27 and row["image_url"] == "https://cdn/27.jpg"


def test_open_artist_validates_its_body(app, client):
    status, body = client.post("/api/artists/open", {"deezer_id": 27})
    assert status == 422 and body["error"]["code"] == "artist_required"
    assert body["error"]["message"] == "Indique le nom de l’artiste."

    status, body = client.post("/api/artists/open", {"deezer_id": "x", "name": "Daft Punk"})
    assert status == 422 and body["error"]["code"] == "deezer_id_invalid"
    assert body["error"]["message"] == "Identifiant d’artiste invalide."


def test_a_liked_track_lifts_an_opened_artist_into_the_library(app, client):
    status, body = client.post("/api/artists/open", {"deezer_id": 27, "name": "Daft Punk"})
    artist_id = body["artist_id"]
    add_track(app, app.music_dir() / "one.m4a", "One More Time", "Daft Punk", "Discovery",
              deezer_id=1001)

    status, body = client.get("/api/artists")
    assert status == 200 and [a["id"] for a in body["items"]] == [artist_id]
    assert body["items"][0]["track_count"] == 1


class FakeTopDeezer:
    """Le seul appel Deezer de la route /api/artists/<id>/top."""

    enabled = True

    def __init__(self, tracks=None, error=None):
        self.tracks = list(tracks or [])
        self.error = error
        self.calls: list[tuple[int, int]] = []

    def top_tracks(self, deezer_id, limit=10):
        self.calls.append((int(deezer_id), int(limit)))
        if self.error:
            raise self.error
        return [dict(track) for track in self.tracks][:limit]


def _deezer_track(deezer_id: int, title: str, *, artist: str = "Daft Punk", album: str | None = None,
                  duration: int = 320, cover: str | None = None) -> dict:
    return {"id": deezer_id, "title": title, "artist": artist, "album": album,
            "duration": duration, "cover": cover}


def _artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name_key = ?", (name,)).fetchone()[0])


def test_artist_top_tracks_route(app, client, tmp_path):
    first_id = add_track(app, tmp_path / "one.m4a", "One More Time", "Daft Punk", "Discovery", deezer_id=1001)
    fallback_id = add_track(app, tmp_path / "two.m4a", "Around the World", "Daft Punk")
    artist_id = _artist_id(app, "daft punk")
    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = 27 WHERE id = ?", (artist_id,))
    app.deezer = FakeTopDeezer([
        _deezer_track(1001, "One More Time", album="Discovery", cover="https://cdn/1.jpg"),
        _deezer_track(1002, "Instant Crush", album="Random Access Memories"),
        _deezer_track(1003, "Around the World"),
    ])

    status, body = client.get(f"/api/artists/{artist_id}/top")

    assert status == 200 and app.deezer.calls == [(27, 10)]
    first, second, third = body["items"]
    assert set(first) == {"title", "artist", "album", "duration", "cover", "cover_raw", "isrc", "deezer_id",
                          "in_library", "available"}
    assert third["available"] is None  # rien de constaté : la lecture reste proposée
    assert first["title"] == "One More Time" and first["deezer_id"] == 1001
    assert first["album"] == "Discovery" and first["duration"] == 320
    assert first["cover"] == "/api/image?u=https%3A%2F%2Fcdn%2F1.jpg"
    assert first["in_library"] == first_id
    assert second["cover"] is None and second["in_library"] is None
    assert third["in_library"] == fallback_id          # retrouvé par titre et artiste, sans deezer_id


def test_artist_top_tracks_without_deezer_id_or_on_a_failure(app, client, tmp_path):
    add_track(app, tmp_path / "one.m4a", "One More Time", "Daft Punk")
    artist_id = _artist_id(app, "daft punk")

    app.deezer = FakeTopDeezer([_deezer_track(1001, "One More Time")])
    status, body = client.get(f"/api/artists/{artist_id}/top")
    assert status == 200 and body == {"items": []}
    assert app.deezer.calls == []

    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = 27 WHERE id = ?", (artist_id,))
    app.deezer = FakeTopDeezer(error=RuntimeError("deezer down"))
    status, body = client.get(f"/api/artists/{artist_id}/top")
    assert status == 200 and body == {"items": []}

    status, body = client.get("/api/artists/999999/top")
    assert status == 404 and body["error"]["code"] == "artist_not_found"


def test_artist_top_tracks_calls_deezer_without_an_open_database(app, client, tmp_path):
    add_track(app, tmp_path / "one.m4a", "One More Time", "Daft Punk")
    artist_id = _artist_id(app, "daft punk")
    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = 27 WHERE id = ?", (artist_id,))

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

    class StrictDeezer(FakeTopDeezer):
        def top_tracks(self, deezer_id, limit=10):
            assert active["count"] == 0, "a SQLite connection is open during top_tracks"
            return super().top_tracks(deezer_id, limit)

    app.db = tracked_db
    app.deezer = StrictDeezer([_deezer_track(1001, "One More Time")])

    status, body = client.get(f"/api/artists/{artist_id}/top")
    assert status == 200 and len(body["items"]) == 1


def test_track_detail_route(app, client, audio_dir):
    library.import_folder(app, str(audio_dir))
    track_id = _rows(app, "SELECT id FROM tracks WHERE title = 'Aube'")[0]["id"]
    status, body = client.get(f"/api/tracks/{track_id}")
    assert status == 200 and body["track"]["title"] == "Aube"
    assert body["track"]["album"] == "Premier Disque"
    assert body["track"]["stream"] == f"/api/stream/{track_id}"


# ---------------------------------------------------------------- likes

def test_like_keeps_liked_at_and_reports_deletable(app, client, tmp_path):
    inside = app.music_dir() / "inside.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", inside)
    inside_id = add_track(app, inside, "Dedans", "X")
    outside = tmp_path / "outside.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", outside)
    outside_id = add_track(app, outside, "Dehors", "X")

    status, body = client.post(f"/api/tracks/{inside_id}/like", {"liked": True})
    assert status == 200 and body["track"]["liked"] is True
    assert body["can_delete_file"] is True
    liked_at = _rows(app, "SELECT liked_at FROM tracks WHERE id = ?", (inside_id,))[0]["liked_at"]
    assert liked_at

    _, body = client.post(f"/api/tracks/{outside_id}/like", {"liked": True})
    assert body["track"]["liked"] is True and body["can_delete_file"] is False

    _, body = client.get("/api/liked")
    assert {t["id"] for t in body["items"]} == {inside_id, outside_id}

    _, body = client.post(f"/api/tracks/{inside_id}/like", {"liked": False})
    assert body["track"]["liked"] is False and body["can_delete_file"] is True
    row = _rows(app, "SELECT liked, liked_at FROM tracks WHERE id = ?", (inside_id,))[0]
    assert row["liked"] == 0 and row["liked_at"] == liked_at

    _, body = client.get("/api/liked")
    assert [t["id"] for t in body["items"]] == [outside_id]

    status, body = client.post(f"/api/tracks/{outside_id}/like", {"liked": "yes"})
    assert status == 422 and body["error"]["code"] == "invalid_liked"
    status, body = client.post("/api/tracks/99999/like", {"liked": True})
    assert status == 404 and body["error"]["code"] == "track_not_found"


# ---------------------------------------------------------------- deletion

def test_remove_track_deletes_file_only_when_allowed(app, client, tmp_path):
    inside = app.music_dir() / "gone.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", inside)
    inside_id = add_track(app, inside, "Partant", "X")
    outside = tmp_path / "kept.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", outside)
    outside_id = add_track(app, outside, "Gardé", "X")

    status, body = client.delete(f"/api/tracks/{outside_id}?delete_file=1")
    assert status == 200 and body == {"deleted": True, "file_deleted": False}
    assert outside.exists()
    assert client.get(f"/api/tracks/{outside_id}")[0] == 404

    status, body = client.delete(f"/api/tracks/{inside_id}?delete_file=1")
    assert status == 200 and body == {"deleted": True, "file_deleted": True}
    assert not inside.exists()

    status, body = client.delete("/api/tracks/99999?delete_file=1")
    assert status == 404 and body["error"]["code"] == "track_not_found"


# ---------------------------------------------------------------- local search

def test_local_search_is_accent_insensitive_and_prefix_first(app, client, tmp_path):
    halo = tmp_path / "halo.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", halo)
    tid = add_track(app, halo, "Halo", "Beyoncé", "B'Day")
    tribute = tmp_path / "tribute.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", tribute)
    add_track(app, tribute, "Hommage", "Beyoncé Tribute")
    band = tmp_path / "band.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", band)
    add_track(app, band, "Reprise", "The Beyoncé Band")

    status, body = client.get("/api/search/local?q=beyonce")
    assert status == 200
    assert tid in [t["id"] for t in body["tracks"]]
    assert [a["name"] for a in body["artists"]] == ["Beyoncé", "Beyoncé Tribute", "The Beyoncé Band"]
    # L'album de « Halo » n'apparaît pas : son titre est aimé, l'album non.
    assert [a["title"] for a in body["albums"]] == []
    client.post(f"/api/albums/{_album_id(app, "B'Day")}/like", {"liked": True})
    _, body = client.get("/api/search/local?q=beyonce")
    assert [a["title"] for a in body["albums"]] == ["B'Day"]
    assert body["playlists"] == []

    client.post("/api/playlists", {"name": "Beyoncé soirée"})
    _, body = client.get("/api/search/local?q=beyonce")
    assert [p["name"] for p in body["playlists"]] == ["Beyoncé soirée"]

    status, body = client.get("/api/search/local?q=")
    assert status == 200
    assert body == {"tracks": [], "albums": [], "artists": [], "playlists": []}


# ---------------------------------------------------------------- import job

def test_import_job_routes(app, client, audio_dir, monkeypatch):
    status, body = client.get("/api/library/import")
    assert status == 200 and body["job"] is None

    status, body = client.post("/api/library/import", {"path": "/nonexistent/melos-test"})
    assert status == 422 and body["error"]["code"] == "path_invalid"

    real = library.import_sources

    def slow_import(app_, sources, progress=None):
        time.sleep(0.5)
        return real(app_, sources, progress=progress)

    monkeypatch.setattr(library, "import_sources", slow_import)

    status, body = client.post("/api/library/import", {"path": str(audio_dir)})
    assert status == 200
    job = body["job"]
    assert job["status"] == "running" and job["path"] == str(audio_dir)
    assert job["paths"] == [str(audio_dir)]
    assert job["started_at"] and job["current"] is None
    assert job["errors"] == [] and job["finished_at"] is None and job["matched"] == 0

    status, body = client.post("/api/library/import", {"path": str(audio_dir)})
    assert status == 409 and body["error"]["code"] == "import_running"

    job = _wait_import(client)
    assert job is not None and job["status"] == "done", job
    assert job["scanned"] == 4 and job["imported"] == 3
    assert job["skipped_unsupported"] == 1 and job["unchanged"] == 0
    assert job["matched"] == 0          # réseau coupé : aucun album relié
    assert job["finished_at"] and job["current"] is None


# ---------------------------------------------------------------- folders

def test_fs_list_hides_hidden_and_counts_audio(client, tmp_path, monkeypatch):
    root = tmp_path / "browse"
    (root / "Alpha").mkdir(parents=True)
    (root / "beta").mkdir()
    (root / ".cache").mkdir()
    (root / "Alpha" / "one.m4a").write_bytes(b"x")
    (root / "Alpha" / "two.mp3").write_bytes(b"x")
    (root / "Alpha" / ".hidden.m4a").write_bytes(b"x")
    (root / "Alpha" / "note.txt").write_text("x")
    (root / "beta" / "three.opus").write_bytes(b"x")

    status, body = client.get(f"/api/fs?path={root}")
    assert status == 200
    assert [e["name"] for e in body["entries"]] == ["Alpha", "beta"]
    assert [e["audio_files"] for e in body["entries"]] == [2, 0]
    assert body["entries"][0]["path"] == str(root / "Alpha")
    assert body["path"] == str(root) and body["parent"] == str(tmp_path)
    assert body["home"] == str(Path.home())

    status, body = client.get("/api/fs?path=/nonexistent-melos-dir")
    assert status == 422 and body["error"]["code"] == "path_invalid"

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: root))
    assert library.fs_list(None)["path"] == str(root)
    assert library.fs_list(str(root))["home"] == str(root)
    assert library.fs_list("/")["parent"] is None


def test_fs_list_root_has_no_parent(tmp_path):
    listing = library.fs_list("/")
    assert listing["parent"] is None
    assert listing["path"] == "/"


def test_a_library_imported_before_the_like_rule_stays_in_the_library(app):
    """Une base d'avant « la bibliothèque, ce sont les likes » garde ses imports en liked = 0 :
    les aimer au démarrage évite de vider la bibliothèque de quelqu'un. Un titre retiré de la
    bibliothèque, lui, garde la date de son dernier like et reste dehors."""
    db = _db_module

    with app.db() as conn:
        artist = models.upsert_artist(conn, "Nuit")
        kept = models.save_track(conn, {"title": "Importé", "artist_id": artist,
                                        "path": "/tmp/importe.m4a", "source": "import"})[0]
        removed = models.save_track(conn, {"title": "Retiré", "artist_id": artist,
                                           "path": "/tmp/retire.m4a", "source": "import"})[0]
        # L'état d'une base d'avant la règle : aimé nul part, et un titre retiré garde sa date.
        conn.execute("UPDATE tracks SET liked = 0, liked_at = NULL WHERE id = ?", (kept,))
        conn.execute("UPDATE tracks SET liked = 0, liked_at = '2026-01-01T00:00:00Z' WHERE id = ?", (removed,))
    db.init(app.config.db_path)
    with app.db() as conn:
        rows = {r["id"]: dict(r) for r in conn.execute("SELECT id, liked, liked_at FROM tracks")}
    assert rows[kept]["liked"] == 1 and rows[kept]["liked_at"]
    assert rows[removed]["liked"] == 0 and rows[removed]["liked_at"] == "2026-01-01T00:00:00Z"


def test_an_imported_file_enters_the_library_liked_and_dated(app):
    with app.db() as conn:
        artist = models.upsert_artist(conn, "Nuit")
        track_id = models.save_track(conn, {"title": "Importé", "artist_id": artist,
                                            "path": "/tmp/importe.m4a", "source": "import"})[0]
        row = dict(conn.execute("SELECT liked, liked_at FROM tracks WHERE id = ?", (track_id,)).fetchone())
    assert row["liked"] == 1 and row["liked_at"]


def test_opening_an_artist_stores_the_raw_picture_once(app, client, audio_dir):
    """L'image est proxifiée au rendu : stocker une adresse déjà proxifiée cassait la photo."""
    status, body = client.post("/api/artists/open", {"deezer_id": 27, "name": "PNL",
                                                     "picture": image_proxy_url("https://cdn-images.deezer.com/a.jpg")})
    assert status == 200
    status, artist = client.get(f"/api/artists/{body['artist_id']}")
    assert status == 200 and artist["artist"]["image"] == image_proxy_url("https://cdn-images.deezer.com/a.jpg")


class FakeAlbumDeezer:
    """search_album + album, les deux appels de la tracklist complète."""

    enabled = True

    def __init__(self, matches=None, album=None, error=None):
        self.matches = list(matches or [])
        self.payload = album
        self.error = error
        self.searches: list[str] = []
        self.albums: list[int] = []

    def search_album(self, query, limit=5):
        self.searches.append(query)
        if self.error:
            raise self.error
        return [dict(m) for m in self.matches][:limit]

    def album(self, deezer_id):
        self.albums.append(int(deezer_id))
        if self.error:
            raise self.error
        return self.payload


def _album_id(app, title: str) -> int:
    with app.db() as conn:
        from melos.models import name_key
        return int(conn.execute("SELECT id FROM albums WHERE title_key = ?", (name_key(title),)).fetchone()[0])


def _deezer_album_payload(deezer_id=11524812, cover="https://cdn/deux-freres.jpg"):
    # Même forme que DeezerClient.album() : l’album à la racine, ses pistes dans `tracks`.
    return {
        "id": deezer_id, "title": "Deux frères", "artist": "PNL", "cover": cover,
        "tracks": [
            {"id": 1, "title": "Menace", "duration": 188, "track_position": 1, "disk_number": 1, "isrc": "FR1"},
            {"id": 2, "title": "Autre temps", "duration": 200, "track_position": 2, "disk_number": 1,
             "isrc": "FR2"},
            {"id": 3, "title": "Fin", "duration": 210, "track_position": 3, "disk_number": 1, "isrc": "FR3"},
        ],
    }


def test_the_album_page_keeps_the_whole_tracklist_of_a_single_downloaded_track(app, client, tmp_path,
                                                                              monkeypatch):
    # La pochette distante est ramenée sur le Mac : albums.cover garde un nom de fichier local,
    # jamais une adresse (le client demanderait /media/covers/https://…).
    monkeypatch.setattr(library.covers, "save_remote_cover",
                        lambda covers_dir, url: ("dz-cover.jpg", b"jpeg"))
    monkeypatch.setattr(library.covers, "bigger_thumbnail", lambda url, size=544: url)
    """Mesuré en vrai : « Menace » téléchargé depuis une fiche d’artiste créait un album d’un seul
    titre, dont la page remplaçait la tracklist entière de Deezer. La fiche Deezer fait foi."""
    track_id = add_track(app, tmp_path / "menace.m4a", "Menace", "PNL", "Deux frères", isrc="FR1")
    album_id = _album_id(app, "Deux frères")
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0 WHERE id = ?", (track_id,))
    app.deezer = FakeAlbumDeezer(
        matches=[{"id": 11524812, "title": "Deux frères", "artist": {"name": "PNL"}}],
        album=_deezer_album_payload())

    status, body = client.get(f"/api/albums/{album_id}/tracklist")

    assert status == 200
    assert [row["title"] for row in body["rows"]] == ["Menace", "Autre temps", "Fin"]
    assert [row["position"] for row in body["rows"]] == [1, 2, 3]
    first = body["rows"][0]
    assert first["track"]["id"] == track_id and first["liked"] is False
    assert body["rows"][1]["track"] is None and body["rows"][1]["liked"] is False
    assert (body["missing"], body["present"], body["source"]) == (2, 1, "deezer")
    assert body["album"]["cover"] == "/media/covers/dz-cover.jpg"  # la pochette Deezer remplace celle de la vidéo

    with app.db() as conn:
        stored = conn.execute("SELECT deezer_id, cover FROM albums WHERE id = ?", (album_id,)).fetchone()
    assert stored["deezer_id"] == 11524812 and stored["cover"] == "dz-cover.jpg"

    # Deuxième visite : plus de recherche, l’identifiant est retenu.
    client.get(f"/api/albums/{album_id}/tracklist")
    assert app.deezer.searches == ["PNL Deux frères"]


def test_the_album_page_falls_back_to_the_library_when_deezer_is_down(app, client, tmp_path):
    add_track(app, tmp_path / "menace.m4a", "Menace", "PNL", "Deux frères")
    album_id = _album_id(app, "Deux frères")
    app.deezer = FakeAlbumDeezer(error=RuntimeError("Deezer indisponible"))

    status, body = client.get(f"/api/albums/{album_id}/tracklist")

    assert status == 200
    assert [row["title"] for row in body["rows"]] == ["Menace"]
    assert body["source"] == "library" and body["missing"] == 0


def test_a_track_known_unavailable_is_flagged_in_the_tracklist(app, client, tmp_path):
    """Une fois constaté introuvable, le morceau s'affiche grisé : on ne propose plus de le lire."""
    add_track(app, tmp_path / "menace.m4a", "Menace", "PNL", "Deux frères")
    album_id = _album_id(app, "Deux frères")
    with app.db() as conn:
        library.availability.remember(conn, "Autre temps", "PNL", 200)
    app.deezer = FakeAlbumDeezer(
        matches=[{"id": 11524812, "title": "Deux frères", "artist": {"name": "PNL"}}],
        album=_deezer_album_payload())

    status, body = client.get(f"/api/albums/{album_id}/tracklist")

    assert status == 200
    by_title = {row["title"]: row for row in body["rows"]}
    assert by_title["Autre temps"]["available"] is False
    assert by_title["Fin"]["available"] is None


def test_a_track_whose_verdict_expired_is_proposed_again(app, client, tmp_path):
    """Le constat d’absence n’est pas éternel : passé le délai, le morceau redevient proposable.

    C’est la seconde moitié de la règle : un titre qui revient dans le catalogue ne doit pas rester
    grisé pour toujours à cause d’une recherche malchanceuse.
    """
    add_track(app, tmp_path / "menace.m4a", "Menace", "PNL", "Deux frères")
    album_id = _album_id(app, "Deux frères")
    old = (datetime.now(timezone.utc)
           - timedelta(days=availability.TTL_DAYS + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with app.db() as conn:
        availability.remember(conn, "Autre temps", "PNL", 200)
        conn.execute("UPDATE unavailable_tracks SET checked_at = ?", (old,))
        conn.commit()
    app.deezer = FakeAlbumDeezer(
        matches=[{"id": 11524812, "title": "Deux frères", "artist": {"name": "PNL"}}],
        album=_deezer_album_payload())

    status, body = client.get(f"/api/albums/{album_id}/tracklist")

    assert status == 200
    by_title = {row["title"]: row for row in body["rows"]}
    assert by_title["Autre temps"]["available"] is None


def test_a_wide_cover_is_replaced_by_the_catalogue_cover(app, client, tmp_path, monkeypatch):
    """Une vignette de clip enregistrée comme pochette est remplacée dès la première visite.

    Mesuré sur la vraie bibliothèque : « Deux frères » gardait une image 400 × 225 tirée d’une vidéo
    « Menace (Paroles) », choisie au téléchargement. La fiche ramène désormais la pochette carrée.
    """
    from test_covers import _png

    add_track(app, tmp_path / "menace.m4a", "Menace", "PNL", "Deux frères")
    album_id = _album_id(app, "Deux frères")
    app.config.covers_dir.mkdir(parents=True, exist_ok=True)
    (app.config.covers_dir / "vignette.png").write_bytes(_png(400, 225))
    with app.db() as conn:
        conn.execute("UPDATE albums SET cover = 'vignette.png', deezer_id = 11524812 WHERE id = ?",
                     (album_id,))

    asked = {}

    def fake_save(covers_dir, url):
        asked["url"] = url
        name = "vraie-pochette.png"
        (covers_dir / name).write_bytes(_png(640, 640))
        return name, b"png"

    monkeypatch.setattr(library.covers, "save_remote_cover", fake_save)
    monkeypatch.setattr(library.covers, "bigger_thumbnail", lambda url, size=544: url)
    app.deezer = FakeAlbumDeezer(album=_deezer_album_payload())

    status, body = client.get(f"/api/albums/{album_id}/tracklist")

    assert status == 200
    assert asked["url"] == "https://cdn/deux-freres.jpg"
    assert body["album"]["cover"] == "/media/covers/vraie-pochette.png"
    with app.db() as conn:
        stored = conn.execute("SELECT cover FROM albums WHERE id = ?", (album_id,)).fetchone()
    assert stored["cover"] == "vraie-pochette.png"

    # Deuxième visite : la pochette carrée est gardée, aucune requête d’image de plus.
    asked.clear()
    client.get(f"/api/albums/{album_id}/tracklist")
    assert asked == {}


def test_the_tracklist_duration_is_the_whole_album_not_only_owned_tracks(app, client, tmp_path,
                                                                        monkeypatch):
    """« 8 min » pour un album de 22 titres : la durée ne comptait que les titres possédés."""
    add_track(app, tmp_path / "menace.m4a", "Menace", "PNL", "Deux frères", isrc="FR1")
    album_id = _album_id(app, "Deux frères")
    with app.db() as conn:
        conn.execute("UPDATE albums SET deezer_id = 11524812 WHERE id = ?", (album_id,))
    monkeypatch.setattr(library.covers, "save_remote_cover", lambda covers_dir, url: (None, None))
    app.deezer = FakeAlbumDeezer(album=_deezer_album_payload())

    status, body = client.get(f"/api/albums/{album_id}/tracklist")

    assert status == 200
    assert body["duration"] == 188 + 200 + 210


def test_an_album_is_liked_for_itself_independently_of_its_tracks(app, client, tmp_path):
    """Aimer l'album l'ajoute à la bibliothèque ; ses titres gardent leur propre like.

    Demande d'Aurélien : aimer des morceaux d'un album n'y fait pas entrer l'album, et aimer
    l'album n'aime aucun de ses morceaux.
    """
    first = add_track(app, tmp_path / "un.m4a", "Un", "Nuit", "Disque", source="search")
    add_track(app, tmp_path / "deux.m4a", "Deux", "Nuit", "Disque", source="search")
    album_id = _album_id(app, "Disque")
    client.post(f"/api/tracks/{first}/like", {"liked": True})

    _, body = client.get("/api/albums")
    assert body["items"] == []                      # un titre aimé ne suffit plus

    status, body = client.post(f"/api/albums/{album_id}/like", {"liked": True})
    assert status == 200 and body["album"]["liked"] is True

    _, albums = client.get("/api/albums")
    assert [a["title"] for a in albums["items"]] == ["Disque"]
    _, tracklist = client.get(f"/api/albums/{album_id}/tracklist")
    assert tracklist["album"]["liked"] is True
    # La tracklist reste entière : les titres non aimés sont là, jouables, hors « Titres likés ».
    assert len(tracklist["rows"]) == 2
    _, liked = client.get("/api/tracks?liked=1")
    assert [t["title"] for t in liked["items"]] == ["Un"]

    status, body = client.post(f"/api/albums/{album_id}/like", {"liked": False})
    assert status == 200 and body["album"]["liked"] is False
    _, albums = client.get("/api/albums")
    assert albums["items"] == []
    # Retirer l'album ne retire aucun morceau de la bibliothèque.
    _, tracks = client.get("/api/tracks")
    assert tracks["total"] >= 1


def test_an_album_like_requires_a_boolean(app, client, tmp_path):
    add_track(app, tmp_path / "un.m4a", "Un", "Nuit", "Disque")
    album_id = _album_id(app, "Disque")
    status, body = client.post(f"/api/albums/{album_id}/like", {"liked": "oui"})
    assert status == 422 and body["error"]["code"] == "liked_invalid"
    status, body = client.post("/api/albums/99999/like", {"liked": True})
    assert status == 404 and body["error"]["code"] == "album_not_found"


# ---------------------------------------------------------------- filtre par artiste (C5)

def test_tracks_filter_by_artist_combines_with_sort_search_and_paging(app, client, tmp_path):
    """`artist=` ne rend que cet artiste, et se combine au tri, à la recherche et à la pagination."""
    _seed_sorts(app, tmp_path)  # Zed : bêta, Alpha ; Amy : Gamma, Écho
    zed = _rows(app, "SELECT id FROM artists WHERE name = 'Zed'")[0]["id"]
    amy = _rows(app, "SELECT id FROM artists WHERE name = 'Amy'")[0]["id"]

    status, body = client.get(f"/api/tracks?artist={zed}")
    assert status == 200 and body["total"] == 2
    assert [t["title"] for t in body["items"]] == ["Alpha", "bêta"]
    assert {t["artist"] for t in body["items"]} == {"Zed"}

    _, body = client.get(f"/api/tracks?artist={zed}&sort=title&order=desc")
    assert [t["title"] for t in body["items"]] == ["bêta", "Alpha"]

    _, body = client.get(f"/api/tracks?artist={amy}&sort=artist")
    assert [t["title"] for t in body["items"]] == ["Écho", "Gamma"]

    # Recherche pleine (deux caractères et plus) : l'index rend la pertinence, le filtre reste posé.
    _, body = client.get(f"/api/tracks?artist={amy}&q=gamma")
    assert [t["title"] for t in body["items"]] == ["Gamma"] and body["total"] == 1
    _, body = client.get(f"/api/tracks?artist={zed}&q=gamma")
    assert body["items"] == [] and body["total"] == 0

    # Recherche d'une lettre (chemin LIKE) : même combinaison (« p » ne sort qu'Alpha chez Zed).
    _, body = client.get(f"/api/tracks?artist={zed}&q=p")
    assert [t["title"] for t in body["items"]] == ["Alpha"]

    _, body = client.get(f"/api/tracks?artist={zed}&sort=title&limit=1&offset=1")
    assert body["total"] == 2 and [t["title"] for t in body["items"]] == ["bêta"]

    # La bibliothèque reste les titres aimés : une écoute de passage du même artiste n'y entre pas.
    add_track(app, tmp_path / "passage.m4a", "Passage", "Zed", source="search")
    _, body = client.get(f"/api/tracks?artist={zed}")
    assert [t["title"] for t in body["items"]] == ["Alpha", "bêta"] and body["total"] == 2


def test_tracks_filter_by_artist_accepts_an_unknown_id_and_refuses_a_bad_one(app, client):
    status, body = client.get("/api/tracks?artist=99999")
    assert status == 200 and body == {"items": [], "total": 0}

    status, body = client.get("/api/tracks?artist=abc")
    assert status == 400 and body["error"]["code"] == "artist_invalid"
    assert body["error"]["message"] == "Identifiant d’artiste invalide."


# ---------------------------------------------------------------- doublons par lien symbolique (C3)

def test_a_symlink_to_an_imported_file_does_not_create_a_second_row(app, tmp_path):
    folder = tmp_path / "liens"
    folder.mkdir()
    real = _copy(folder, "Vrai.m4a")
    (folder / "Lien.m4a").symlink_to(real)

    result = library.import_folder(app, str(folder))

    assert result["scanned"] == 2
    assert result["imported"] == 1 and result["unchanged"] == 1
    assert len(_rows(app, "SELECT id FROM tracks")) == 1


def test_two_folders_overlapping_through_a_symlink_import_one_row(app, tmp_path):
    real_dir = tmp_path / "vraie"
    real_dir.mkdir()
    real = _copy(real_dir, "Titre.m4a")
    link_dir = tmp_path / "lien"
    link_dir.symlink_to(real_dir, target_is_directory=True)

    first = library.import_folder(app, str(real_dir))
    second = library.import_folder(app, str(link_dir))

    assert first["imported"] == 1
    assert second["imported"] == 0 and second["unchanged"] == 1
    rows = _rows(app, "SELECT id, path FROM tracks")
    assert len(rows) == 1 and rows[0]["path"] == str(real)


# ---------------------------------------------------------------- adopter un fichier (A11 / J4)

def test_adopt_imports_the_file_without_touching_it(app, client, tmp_path):
    path = _copy(tmp_path / "ailleurs", "Seul.m4a")
    before = path.stat()

    status, body = client.post("/api/library/adopt", {"paths": [str(path)]})

    assert status == 200 and body["skipped"] == [] and len(body["added"]) == 1
    row = _rows(app, "SELECT * FROM tracks WHERE id = ?", (body["added"][0],))[0]
    assert row["path"] == str(path)
    assert row["source"] == "import" and row["liked"] == 1 and row["managed"] == 0
    assert path.exists()
    after = path.stat()
    assert (after.st_size, after.st_mtime, str(path)) == (before.st_size, before.st_mtime, str(path))


def test_adopt_reads_tags_like_a_folder_import(app, tmp_path):
    folder = tmp_path / "adoption"
    folder.mkdir()
    path = _copy(folder, "07 Peu importe.m4a")
    write_m4a_tags(path, title="Titre lu", artist="Interprète", album="Disque",
                   album_artist="Interprète", track_no=7, year=2021)

    result = library.adopt_files(app, [str(path)])

    assert len(result["added"]) == 1
    row = _rows(app, "SELECT t.*, ar.name AS artist, al.title AS album, al.liked AS album_liked "
                     "FROM tracks t JOIN artists ar ON ar.id = t.artist_id "
                     "LEFT JOIN albums al ON al.id = t.album_id")[0]
    assert row["title"] == "Titre lu" and row["artist"] == "Interprète"
    assert row["album"] == "Disque" and row["track_no"] == 7 and row["year"] == 2021
    # Un import aime l'album qu'il apporte, comme l'import de dossier.
    assert row["album_liked"] == 1


def test_adopt_refuses_missing_unsupported_and_directories(app, tmp_path):
    folder = tmp_path / "adoption"
    folder.mkdir()
    _copy(folder, "Ignoré.opus", "tone-d.opus")

    result = library.adopt_files(app, [str(folder / "absent.m4a"), str(folder / "Ignoré.opus"),
                                       str(folder), ""])

    assert result["added"] == []
    reasons = {Path(item["path"]).name: item["reason"] for item in result["skipped"]}
    assert reasons["absent.m4a"] == "Fichier introuvable."
    assert reasons["Ignoré.opus"] == "Format non pris en charge."
    assert reasons["adoption"] == "Ce n’est pas un fichier."
    assert result["skipped"][-1] == {"path": "", "reason": "Chemin invalide."}
    assert _rows(app, "SELECT id FROM tracks") == []


def test_adopt_skips_a_file_already_in_the_library(app, tmp_path):
    path = _copy(tmp_path / "ailleurs", "Connu.m4a")
    add_track(app, path, "Connu", "Artiste")

    result = library.adopt_files(app, [str(path)])

    assert result["added"] == []
    assert result["skipped"] == [{"path": str(path), "reason": "Déjà dans la bibliothèque."}]
    assert len(_rows(app, "SELECT id FROM tracks")) == 1


def test_adopt_skips_a_symlink_to_a_file_already_present(app, tmp_path):
    folder = tmp_path / "ailleurs"
    folder.mkdir()
    path = _copy(folder, "Connu.m4a")
    add_track(app, path, "Connu", "Artiste")
    link = tmp_path / "lien.m4a"
    link.symlink_to(path)

    result = library.adopt_files(app, [str(link)])

    assert result["added"] == []
    assert result["skipped"] == [{"path": str(link), "reason": "Déjà dans la bibliothèque."}]
    assert len(_rows(app, "SELECT id FROM tracks")) == 1


def test_adopt_takes_several_files_and_reports_each_refusal(app, tmp_path):
    first = _copy(tmp_path / "a", "Un.m4a")
    second = _copy(tmp_path / "b", "Deux.m4a")
    third = _copy(tmp_path / "b", "Encore.m4a")

    result = library.adopt_files(app, [str(first), str(third), str(second), str(third)])

    assert len(result["added"]) == 3
    assert result["skipped"] == [{"path": str(third), "reason": "Déjà dans la bibliothèque."}]


def test_adopt_route_rejects_a_bad_paths_field(client):
    status, body = client.post("/api/library/adopt", {})
    assert status == 422 and body["error"]["code"] == "paths_required"
    status, body = client.post("/api/library/adopt", {"paths": "x"})
    assert status == 422 and body["error"]["code"] == "paths_required"
    status, body = client.post("/api/library/adopt", {"paths": []})
    assert status == 422 and body["error"]["code"] == "paths_required"


# ---------------------------------------------------------------- import : un dossier ou des fichiers (J1)

class FakeCatalogue:
    """Même forme que `DeezerClient` (voir melos/deezer.py), pas une forme inventée pour le test.

    `search_album` rend des lignes d'Album (`artist` en chaîne, `cover`, `nb_tracks`), `album` rend
    la fiche complète avec ses `tracks` numérotées (`track_position`, `disk_number`).
    """

    enabled = True

    def __init__(self, albums=None, error=None):
        self.albums = list(albums or [])
        self.error = error
        self.searches: list[str] = []
        self.reads: list[int] = []

    def search_album(self, query, limit=5):
        self.searches.append(query)
        if self.error:
            raise self.error
        keys = ("id", "title", "artist", "artist_id", "release_date", "record_type", "cover", "nb_tracks")
        return [{key: album.get(key) for key in keys} for album in self.albums][:limit]

    def album(self, deezer_id):
        self.reads.append(int(deezer_id))
        if self.error:
            raise self.error
        for album in self.albums:
            if int(album["id"]) == int(deezer_id):
                return {**album, "tracks": [dict(track) for track in album.get("tracks") or []]}
        return None


def _catalogue_payload(deezer_id: int = 11524812, title: str = "Deux frères", artist: str = "PNL",
                       release_date: str = "2019-04-05",
                       cover: str = "https://cdn/deux-freres.jpg", tracks=()) -> dict:
    rows = [
        {"id": deezer_id * 10 + index, "title": name, "artist": artist, "artist_id": 27,
         "album": title, "album_id": deezer_id, "duration": 180, "isrc": f"FR{index:03d}",
         "track_position": index, "disk_number": 1, "cover": cover, "release_date": release_date}
        for index, name in enumerate(tracks, 1)
    ]
    return {"id": deezer_id, "title": title, "artist": artist, "artist_id": 27,
            "release_date": release_date, "record_type": "album", "cover": cover,
            "nb_tracks": len(rows), "tracks": rows}


def _tagged_folder(directory: Path, titles, *, album=None, artist="PNL", album_artist=None,
                   track_numbers=None, loose=False, cover=False, year=None) -> Path:
    """Un dossier de fichiers m4a tagués, sans numéro de piste ni année sauf demande.

    Chaque fichier part de `tone-frag.m4a`, qui n'a aucun tag : ce qu'on écrit est exactement ce que
    l'import lira. `loose` n'écrit rien du tout, comme un dossier de musique en vrac.
    """
    directory.mkdir(parents=True, exist_ok=True)
    for index, title in enumerate(titles, 1):
        path = directory / f"{index:02d} {title}.m4a"
        shutil.copy(FIXTURES / "tone-frag.m4a", path)
        if not loose:
            write_m4a_tags(path, title=title, artist=artist, album=album,
                           album_artist=album_artist or artist,
                           track_no=(track_numbers or {}).get(title), year=year)
    if cover:
        shutil.copy(FIXTURES / "cover.jpg", directory / "cover.jpg")
    return directory


def test_import_takes_a_lone_file_through_path(app, client, tmp_path):
    """{path} accepte un fichier seul, avec les mêmes règles qu'un fichier de dossier."""
    path = _tagged_folder(tmp_path / "ailleurs", ["Seul"], album="Disque") / "01 Seul.m4a"
    before = path.stat()

    status, body = client.post("/api/library/import", {"path": str(path)})

    assert status == 200 and body["job"]["path"] == str(path)
    job = _wait_import(client)
    assert job["status"] == "done" and job["scanned"] == 1 and job["imported"] == 1
    assert job["skipped_unsupported"] == 0 and job["errors"] == []
    row = _rows(app, "SELECT * FROM tracks")[0]
    assert row["path"] == str(path) and row["title"] == "Seul"
    assert row["source"] == "import" and row["managed"] == 0 and row["liked"] == 1
    assert row["album_id"] is not None and _album_titles(app) == {"Disque"}
    after = path.stat()
    assert (after.st_size, after.st_mtime) == (before.st_size, before.st_mtime)


def test_import_takes_files_and_folders_mixed_in_one_job(app, client, tmp_path):
    folder = _tagged_folder(tmp_path / "dossier", ["Un", "Deux"], album="Dossier")
    lone = _tagged_folder(tmp_path / "seuls", ["Trois"], album="Isole") / "01 Trois.m4a"

    status, body = client.post("/api/library/import", {"paths": [str(folder), str(lone)]})

    assert status == 200
    job = body["job"]
    assert job["paths"] == [str(folder), str(lone)]
    assert job["path"] == f"{folder} et 1 autre"
    job = _wait_import(client)
    assert job["status"] == "done" and job["scanned"] == 3 and job["imported"] == 3
    assert {r["title"] for r in _rows(app, "SELECT title FROM tracks")} == {"Un", "Deux", "Trois"}
    assert _album_titles(app) == {"Dossier", "Isole"}
    assert (folder / "01 Un.m4a").exists() and lone.exists()


def test_a_folder_that_is_an_album_is_linked_to_the_catalogue(app, monkeypatch, tmp_path):
    """Trois pistes du même album : identifiant, pochette, année et numéros viennent du catalogue."""
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])
    asked: list[str] = []

    def fake_cover(covers_dir, url):
        asked.append(url)
        return "catalogue.jpg", b"jpg"

    monkeypatch.setattr(library.covers, "save_remote_cover", fake_cover)
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"],
                            album="Deux frères", cover=True)

    result = library.import_folder(app, str(folder))

    assert result["matched"] == 1 and result["imported"] == 3
    assert app.deezer.searches == ["PNL Deux frères"]
    assert app.deezer.reads == [11524812]
    album = _rows(app, "SELECT * FROM albums")
    assert len(album) == 1
    assert album[0]["deezer_id"] == 11524812
    assert album[0]["cover"] == "catalogue.jpg" and album[0]["year"] == 2019
    assert asked == ["https://cdn/deux-freres.jpg"]
    numbers = {r["title"]: (r["track_no"], r["disc_no"]) for r in _rows(
        app, "SELECT title, track_no, disc_no FROM tracks")}
    assert numbers == {"Menace": (1, 1), "Autre temps": (2, 1), "Fin": (3, 1)}


class LiteralCatalogue(FakeCatalogue):
    """Une recherche qui, comme le vrai catalogue, ne trouve rien quand la requête porte une mention
    d'édition que la fiche n'a pas : « Moby Play (Deluxe Edition) » rend 0 résultat, « Moby play » rend
    « Play » (mesuré le 8 décembre contre l'API publique)."""

    def search_album(self, query, limit=5):
        rows = super().search_album(query, limit)
        words = set(models.name_key(query).split())
        return [r for r in rows if set(models.name_key(r["title"]).split()) | {"pnl"} >= words]


def test_an_edition_mention_does_not_hide_the_album_from_the_catalogue(app, monkeypatch, tmp_path):
    """J2 : le titre « Deux frères (Deluxe Edition) » trouve la fiche « Deux frères » par une seconde
    recherche sans la mention ; la règle des titres décide ensuite comme d'habitude."""
    app.config.network = True
    app.deezer = LiteralCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])
    monkeypatch.setattr(library.covers, "save_remote_cover", lambda d, u: ("c.jpg", b"jpg"))
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"],
                            album="Deux frères (Deluxe Edition)")

    result = library.import_folder(app, str(folder))

    assert result["matched"] == 1
    assert app.deezer.searches == ["PNL Deux frères (Deluxe Edition)", "PNL deux freres"]
    assert _rows(app, "SELECT deezer_id FROM albums")[0]["deezer_id"] == 11524812


def test_an_edition_group_leaves_with_its_year():
    """« (Remastered 2011) » part en entier : l'année d'une réédition n'est pas un mot du titre."""
    assert library._editionless_key("Discovery (Remastered 2011)") == "discovery"
    assert library._editionless_key("Nevermind [20th Anniversary Edition]") == "nevermind"
    assert library._editionless_key("Rumours - 2004 Remaster") == "rumours"
    # Une parenthèse qui n'est pas une édition reste : c'est le titre.
    assert library._editionless_key("Abbey Road (2019 Mix)") == "abbey road 2019 mix"
    assert library._editionless_key("Live (à Bercy)") == "live a bercy"
    assert library.album_title_matches("Discovery (Remastered 2011)", "Discovery")


def test_a_title_without_edition_mention_is_searched_once(app, tmp_path):
    app.config.network = True
    app.deezer = LiteralCatalogue([])
    folder = _tagged_folder(tmp_path / "album", ["Un", "Deux", "Trois"], album="Inconnu au bataillon")

    library.import_folder(app, str(folder))

    assert app.deezer.searches == ["PNL Inconnu au bataillon"]


def test_an_album_already_linked_is_not_searched_again(app, tmp_path):
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"], album="Deux frères")
    app.config.network = False
    library.import_folder(app, str(folder))                      # l'import, sans catalogue
    with app.db() as conn:
        conn.execute("UPDATE albums SET deezer_id = 11524812")
    for path in sorted(folder.glob("*.m4a")):                   # force une relecture des tags
        stat = path.stat()
        os.utime(path, (stat.st_atime + 5, stat.st_mtime + 5))

    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])
    result = library.import_folder(app, str(folder))

    assert result["updated"] == 3 and result["matched"] == 0
    assert app.deezer.searches == [] and app.deezer.reads == []


def test_two_tracks_are_not_an_album_and_ask_nothing_to_the_catalogue(app, tmp_path):
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps"])])
    folder = _tagged_folder(tmp_path / "duo", ["Menace", "Autre temps"], album="Deux frères")

    result = library.import_folder(app, str(folder))

    assert result["imported"] == 2 and result["matched"] == 0
    assert app.deezer.searches == [] and app.deezer.reads == []
    album = _rows(app, "SELECT deezer_id, cover FROM albums")[0]
    assert album["deezer_id"] is None


def test_a_cut_network_imports_everything_without_asking_the_catalogue(app, tmp_path):
    app.config.network = False                       # --offline
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"], album="Deux frères")

    result = library.import_folder(app, str(folder))

    assert result["status"] == "done" and result["imported"] == 3 and result["matched"] == 0
    assert app.deezer.searches == [] and app.deezer.reads == []
    assert _rows(app, "SELECT deezer_id FROM albums")[0]["deezer_id"] is None


def test_a_catalogue_failure_leaves_the_import_complete_and_the_album_untouched(app, tmp_path):
    app.config.network = True
    app.deezer = FakeCatalogue(error=RuntimeError("catalogue muet"))
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"], album="Deux frères")

    result = library.import_folder(app, str(folder))

    assert result["status"] == "done" and result["imported"] == 3
    assert result["matched"] == 0 and result["errors"] == []
    album = _rows(app, "SELECT deezer_id, year FROM albums")[0]
    assert album["deezer_id"] is None
    assert len(_rows(app, "SELECT id FROM tracks")) == 3


def test_the_album_artist_must_match_the_catalogue(app, tmp_path):
    """Même titre, autre artiste : ce n'est pas le même album, et rien ne se relie."""
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(title="Deux frères", artist="Un Homme Et Une Femme",
                                                   tracks=["Menace", "Autre temps", "Fin"])])
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"], album="Deux frères")

    result = library.import_folder(app, str(folder))

    assert result["matched"] == 0 and len(app.deezer.searches) == 1
    assert app.deezer.reads == []                    # la fiche n'a même pas été lue
    assert _rows(app, "SELECT deezer_id FROM albums")[0]["deezer_id"] is None


def test_an_imported_album_joins_the_sheet_that_already_carries_the_catalogue_id(app, monkeypatch, tmp_path):
    """Une fiche du même album existe déjà (téléchargement, sous un autre titre) : les pistes la rejoignent."""
    app.config.network = True
    downloaded = app.music_dir() / "menace.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", downloaded)
    add_track(app, downloaded, "Menace", "PNL", "Deux frères (Deluxe)")
    with app.db() as conn:
        conn.execute("UPDATE albums SET deezer_id = 11524812, cover = 'deja-la.jpg'")
    album_id = _album_id(app, "Deux frères (Deluxe)")
    monkeypatch.setattr(library.covers, "save_remote_cover", lambda covers_dir, url: ("neuve.jpg", b"jpg"))
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"], album="Deux frères")

    result = library.import_folder(app, str(folder))

    assert result["matched"] == 1 and result["imported"] == 3
    albums = _rows(app, "SELECT id, title, deezer_id, cover, liked FROM albums")
    assert len(albums) == 1                                   # pas de seconde fiche
    assert albums[0]["id"] == album_id and albums[0]["title"] == "Deux frères (Deluxe)"
    # La fiche existait avant l'import : elle garde son like (ici aucun), V7.
    assert albums[0]["deezer_id"] == 11524812 and albums[0]["liked"] == 0
    rows = _rows(app, "SELECT album_id, track_no FROM tracks ORDER BY title")
    assert {r["album_id"] for r in rows} == {album_id} and len(rows) == 4
    assert sorted(r["track_no"] for r in rows if r["track_no"]) == [1, 2, 3]


def test_the_catalogue_is_asked_without_any_open_database(app, monkeypatch, tmp_path):
    """Le réseau ne s'appelle jamais sous une connexion SQLite ouverte."""
    app.config.network = True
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

    class StrictCatalogue(FakeCatalogue):
        def search_album(self, query, limit=5):
            assert active["count"] == 0, "une connexion SQLite est ouverte pendant le réseau"
            return super().search_album(query, limit)

        def album(self, deezer_id):
            assert active["count"] == 0, "une connexion SQLite est ouverte pendant le réseau"
            return super().album(deezer_id)

    app.db = tracked_db
    app.deezer = StrictCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])
    monkeypatch.setattr(library.covers, "save_remote_cover", lambda covers_dir, url: (None, None))
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"], album="Deux frères")

    result = library.import_folder(app, str(folder))

    assert result["matched"] == 1 and len(app.deezer.searches) == 1


def test_a_loose_folder_imports_as_tracks_without_inventing_an_album(app, tmp_path):
    """J3 : ni le nom du dossier, ni un titre d'album par fichier ne créent un album."""
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Un", "Deux", "Trois"])])
    folder = tmp_path / "Vrac"
    folder.mkdir()
    for name in ("Un", "Deux", "Trois"):
        shutil.copy(FIXTURES / "tone-frag.m4a", folder / f"{name}.m4a")

    result = library.import_folder(app, str(folder))

    assert result["imported"] == 3 and result["matched"] == 0
    assert _album_titles(app) == set()
    assert all(r["album_id"] is None for r in _rows(app, "SELECT album_id FROM tracks"))
    assert app.deezer.searches == []


def test_three_tracks_with_three_album_titles_are_not_an_album(app, tmp_path):
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Un", "Deux", "Trois"])])
    folder = tmp_path / "melange"
    folder.mkdir()
    for index, (title, album) in enumerate((("Un", "Alpha"), ("Deux", "Beta"), ("Trois", "Gamma")), 1):
        path = folder / f"{index:02d} {title}.m4a"
        shutil.copy(FIXTURES / "tone-frag.m4a", path)
        write_m4a_tags(path, title=title, artist="PNL", album=album, album_artist="PNL")

    result = library.import_folder(app, str(folder))

    assert result["imported"] == 3 and result["matched"] == 0
    assert app.deezer.searches == []
    assert _album_titles(app) == {"Alpha", "Beta", "Gamma"}


def test_album_title_matching_ignores_edition_mentions():
    assert library.album_title_matches("Deux frères", "Deux frères")
    assert library.album_title_matches("Deux frères", "Deux frères (Deluxe)")
    assert library.album_title_matches("Deux frères (Deluxe)", "Deux frères")
    assert library.album_title_matches("Deux frères", "Deux frères — Remastered 2011")
    assert library.album_title_matches("Deux frères", "Deux frères (Édition collector)")
    assert library.album_title_matches("Deux Frères", "deux freres")          # casse et accents
    assert not library.album_title_matches("Deux frères", "Trois frères")
    assert not library.album_title_matches("Deux frères", "Deux")
    assert not library.album_title_matches("", "Deux frères")
    assert not library.album_title_matches(None, "Deux frères")


def test_the_import_never_touches_the_files_it_reads(app, monkeypatch, tmp_path):
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])
    monkeypatch.setattr(library.covers, "save_remote_cover", lambda covers_dir, url: ("c.jpg", b"jpg"))
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"], album="Deux frères")
    lone = _tagged_folder(tmp_path / "seul", ["Seul"], album="Ailleurs") / "01 Seul.m4a"
    before = {path: (path.stat().st_size, path.stat().st_mtime)
              for path in sorted(folder.glob("*.m4a")) + [lone]}

    library.import_sources(app, [folder, lone])

    after = {path: (path.stat().st_size, path.stat().st_mtime) for path in before}
    assert after == before


def test_fs_list_offers_audio_files_next_to_folders(client, tmp_path):
    root = tmp_path / "browse"
    root.mkdir()
    (root / "Alpha").mkdir()
    (root / "Un titre.m4a").write_bytes(b"x")
    (root / "Ignoré.opus").write_bytes(b"x")
    (root / ".cache.m4a").write_bytes(b"x")

    status, body = client.get(f"/api/fs?path={root}")

    assert status == 200
    assert [(e["name"], e["kind"]) for e in body["entries"]] == [("Alpha", "folder"), ("Un titre.m4a", "file")]
    assert body["entries"][0]["audio_files"] == 0
    assert body["entries"][1]["path"] == str(root / "Un titre.m4a")


