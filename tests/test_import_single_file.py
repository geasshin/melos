"""Import d'un fichier seul (J4) : le même chemin qu'un dossier, avec ses garde-fous.

Les imports de dossier vivent dans test_library.py ; ces tests fixent les promesses du lot : un
fichier entre avec son album lu dans ses tags, le même fichier pointé deux fois ne fait pas de
doublon, un format refusé répond proprement avant tout travail, et le fichier d'origine n'est
jamais touché (taille, date, somme).
"""
from __future__ import annotations

import hashlib
import shutil
import time
from pathlib import Path

from conftest import FIXTURES

from melos.tags import write_m4a_tags


def _lone_file(directory: Path, name: str = "01 Seul.m4a", *,
               title: str = "Seul", artist: str = "Artiste Isolé", **tags) -> Path:
    """Un m4a tagué hors de la bibliothèque, comme un titre acheté ailleurs ou retrouvé sur un disque."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    shutil.copy(FIXTURES / "tone-frag.m4a", path)
    write_m4a_tags(path, title=title, artist=artist, **tags)
    return path


def _wait_import(client, timeout: float = 20.0) -> dict:
    """Attend la fin du job d'import et rend son état."""
    deadline = time.time() + timeout
    job = None
    while time.time() < deadline:
        status, body = client.get("/api/library/import")
        assert status == 200
        job = body["job"]
        if job and job["status"] in ("done", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"import did not finish: {job}")


class _RecordingCatalogue:
    """Un catalogue qui note les recherches : un album d'une piste ne doit pas en déclencher."""

    enabled = True

    def __init__(self):
        self.searches: list[str] = []

    def search_album(self, query, limit=5):
        self.searches.append(query)
        return []


def test_a_lone_m4a_enters_with_its_album_and_its_file_is_untouched(app, client, tmp_path):
    """Un fichier seul entre par `{path}`, son album se lit dans ses tags, son fichier ne bouge pas."""
    path = _lone_file(tmp_path / "achat", title="Seul", artist="Artiste Isolé",
                      album="Disque Isolé", album_artist="Artiste Isolé", track_no=4, year=2021)
    before_bytes = path.read_bytes()
    before = path.stat()
    catalogue = _RecordingCatalogue()
    app.config.network = True
    app.deezer = catalogue

    status, body = client.post("/api/library/import", {"path": str(path)})

    assert status == 200
    assert body["job"]["paths"] == [str(path)]
    job = _wait_import(client)
    assert job["status"] == "done" and job["errors"] == []
    assert (job["scanned"], job["imported"], job["updated"], job["unchanged"]) == (1, 1, 0, 0)

    with app.db() as conn:
        row = dict(conn.execute(
            "SELECT t.*, ar.name AS artist_name, al.title AS album_title, al.liked AS album_liked "
            "FROM tracks t JOIN artists ar ON ar.id = t.artist_id "
            "LEFT JOIN albums al ON al.id = t.album_id").fetchone())
        counts = tuple(conn.execute(
            "SELECT (SELECT COUNT(*) FROM tracks), (SELECT COUNT(*) FROM albums), "
            "(SELECT COUNT(*) FROM artists)").fetchone())

    assert row["title"] == "Seul"
    assert row["artist_name"] == "Artiste Isolé" and row["artist_credit"] == "Artiste Isolé"
    assert row["album_title"] == "Disque Isolé" and row["album_liked"] == 1
    assert row["track_no"] == 4 and row["year"] == 2021
    assert row["path"] == str(path) and row["mime"] == "audio/mp4"
    assert row["source"] == "import" and row["managed"] == 0 and row["liked"] == 1
    assert counts == (1, 1, 1)
    # Un album d'une seule piste existe par ses tags, mais ne part pas au catalogue (trois pistes).
    assert catalogue.searches == []

    # Aucune écriture dans l'origine : même taille, même date, même somme.
    assert path.read_bytes() == before_bytes
    after = path.stat()
    assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)
    assert (hashlib.sha256(path.read_bytes()).hexdigest()
            == hashlib.sha256(before_bytes).hexdigest())
    # Jamais copié sous la bibliothèque : sa ligne pointe le fichier là où il est.
    assert list(app.music_dir().iterdir()) == []


def test_pointing_the_same_lone_file_twice_leaves_one_track(app, client, tmp_path):
    """Deux imports du même fichier : la seconde passe le reconnaît, un seul morceau en base."""
    path = _lone_file(tmp_path / "ailleurs", title="Unique", artist="Artiste", album="Album")

    status, _ = client.post("/api/library/import", {"path": str(path)})
    assert status == 200
    first = _wait_import(client)
    assert first["status"] == "done" and first["imported"] == 1 and first["unchanged"] == 0

    status, _ = client.post("/api/library/import", {"path": str(path)})
    assert status == 200
    second = _wait_import(client)

    assert second["status"] == "done" and second["errors"] == []
    assert (second["scanned"], second["imported"], second["updated"], second["unchanged"]) == (1, 0, 0, 1)
    with app.db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, path, title FROM tracks")]
    assert len(rows) == 1
    assert rows[0]["path"] == str(path) and rows[0]["title"] == "Unique"


def test_a_lone_file_that_cannot_be_played_is_refused_before_any_work(client, tmp_path):
    """Un format refusé (Opus) ou un fichier qui n'est pas de l'audio : 422, message clair, aucun job."""
    opus = tmp_path / "morceau.opus"
    opus.write_bytes(b"OggS")
    status, body = client.post("/api/library/import", {"path": str(opus)})
    assert status == 422
    assert body["error"]["code"] == "path_invalid"
    assert body["error"]["message"] == "Format non pris en charge : morceau.opus."

    notes = tmp_path / "notes.txt"
    notes.write_text("pas de la musique")
    status, body = client.post("/api/library/import", {"path": str(notes)})
    assert status == 422
    assert body["error"]["code"] == "path_invalid"
    assert body["error"]["message"] == "Ce n’est pas un fichier audio : notes.txt."

    status, body = client.get("/api/library/import")
    assert status == 200 and body["job"] is None
