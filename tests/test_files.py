"""Fichiers : corbeille du Mac, téléchargement interrompu, disque plein, fichier illisible.

Aucun test n'appelle la vraie corbeille : la fixture autouse `moved_to_trash` de conftest.py
remplace `melos.trash.move_to_trash` dans tous les tests.
"""
from __future__ import annotations

import errno
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import FIXTURES, add_track
from melos import dlqueue, downloader, models, trash

MESSAGE_CORBEILLE = "Impossible de mettre le fichier à la corbeille. Rien n’a été supprimé."
VIDEO = "NPdgPZ0u3zQ"
TITLE = "Monkeys Spinning Monkeys"
ARTIST = "Kevin MacLeod"
ALBUM = "Monkeys Spinning Monkeys"


# ---------------------------------------------------------------- helpers

def make_job(app, **fields) -> int:
    values = {"source": "search", "title": TITLE, "artist": ARTIST, "album": ALBUM, "duration": 3.0,
              "video_id": VIDEO}
    values.update(fields)
    with app.db() as conn:
        return dlqueue.create_download(conn, **values)


def job_row(app, job_id: int) -> dict:
    with app.db() as conn:
        return dict(conn.execute("SELECT * FROM downloads WHERE id = ?", (job_id,)).fetchone())


def count_tracks(app) -> int:
    with app.db() as conn:
        return conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]


def track_exists(app, track_id: int) -> bool:
    with app.db() as conn:
        return conn.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone() is not None


def workdir(app) -> Path:
    return app.music_dir() / downloader.TEMP_DIR_NAME


@pytest.fixture
def no_cover(monkeypatch):
    """Une pochette ne se télécharge jamais dans un test."""
    monkeypatch.setattr("melos.covers.save_remote_cover", lambda covers_dir, url: (None, None))


@pytest.fixture
def fake_track_file(app):
    """Un vrai m4a de trois secondes, posé dans le dossier musique (donc supprimable)."""
    def make(name: str = "a.m4a") -> Path:
        path = app.music_dir() / name
        shutil.copy(FIXTURES / "tone-a.m4a", path)
        return path
    return make


def _boom_trash(moved: list[str]):
    def boom(path):
        moved.append(str(path))
        raise trash.TrashError(MESSAGE_CORBEILLE)
    return boom


# ---------------------------------------------------------------- A5, la corbeille

def test_the_trash_commands_go_system_tool_then_finder(monkeypatch):
    monkeypatch.setattr(trash, "TRASH_BIN", sys.executable)  # un fichier qui existe, jamais lancé
    commands = trash.commands('/tmp/x "y".m4a')
    assert commands[0] == [sys.executable, '/tmp/x "y".m4a']
    assert commands[1][:2] == ["/usr/bin/osascript", "-e"]
    assert 'POSIX file "/tmp/x \\"y\\".m4a"' in commands[1][2]

    monkeypatch.setattr(trash, "TRASH_BIN", "/inexistant/trash")
    assert [cmd[0] for cmd in trash.commands("/tmp/x.m4a")] == ["/usr/bin/osascript"]


def test_delete_track_gives_the_file_to_the_trash(app, fake_track_file, moved_to_trash):
    path = fake_track_file()
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque")

    with app.db() as conn:
        result = models.delete_track(conn, track_id, app.music_dir(), delete_file=True)

    assert result == {"deleted": True, "file_deleted": True}
    assert moved_to_trash == [str(path)]
    assert not path.exists() and not track_exists(app, track_id)


def test_delete_track_never_unlinks_the_track_itself(app, fake_track_file, monkeypatch):
    """La preuve par le fichier : si delete_track appelait os.unlink, le fichier ne serait plus là."""
    path = fake_track_file()
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque")
    seen: list[str] = []
    monkeypatch.setattr(trash, "move_to_trash", lambda p: seen.append(str(p)))  # ne déplace rien

    with app.db() as conn:
        result = models.delete_track(conn, track_id, app.music_dir(), delete_file=True)

    assert seen == [str(path)]
    assert result["file_deleted"] is True
    assert path.exists()  # passé par la corbeille factice, pas par unlink
    assert not track_exists(app, track_id)


def test_delete_track_without_delete_file_touches_nothing(app, fake_track_file, moved_to_trash):
    path = fake_track_file()
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque")

    with app.db() as conn:
        result = models.delete_track(conn, track_id, app.music_dir(), delete_file=False)

    assert result == {"deleted": True, "file_deleted": False}
    assert moved_to_trash == [] and path.exists()


def test_an_imported_file_outside_the_music_folder_never_reaches_the_trash(app, tmp_path,
                                                                          moved_to_trash):
    path = tmp_path / "ailleurs.m4a"  # hors du dossier musique
    shutil.copy(FIXTURES / "tone-a.m4a", path)
    track_id = add_track(app, path, "Dehors", "X")

    with app.db() as conn:
        result = models.delete_track(conn, track_id, app.music_dir(), delete_file=True)

    assert result == {"deleted": True, "file_deleted": False}
    assert moved_to_trash == [] and path.exists()


def test_an_imported_file_leaves_and_the_row_goes_wherever_it_lives(app, client, tmp_path,
                                                                   moved_to_trash):
    """La règle de suppression, ses trois preuves dans un seul test.

    Un fichier importé n’appartient pas à Melos : même avec `delete_file`, il n’est ni effacé ni
    envoyé à la corbeille, et la ligne quitte la bibliothèque. Un fichier géré hors du dossier
    musique, lui, part : c’est `managed` qui autorise, pas le chemin seul.
    """
    content = (FIXTURES / "tone-a.m4a").read_bytes()
    imported = tmp_path / "importes" / "ailleurs.m4a"
    imported.parent.mkdir()
    imported.write_bytes(content)
    imported_id = add_track(app, imported, "Importé", "X")

    status, body = client.delete(f"/api/tracks/{imported_id}?delete_file=1")

    assert status == 200 and body == {"deleted": True, "file_deleted": False}
    assert moved_to_trash == []
    assert imported.exists() and imported.read_bytes() == content
    assert not track_exists(app, imported_id)

    managed = tmp_path / "geres" / "dedans.m4a"  # hors du dossier musique, mais créé par Melos
    managed.parent.mkdir()
    managed.write_bytes(content)
    managed_id = add_track(app, managed, "Téléchargé", "X", managed=1)

    status, body = client.delete(f"/api/tracks/{managed_id}?delete_file=1")

    assert status == 200 and body == {"deleted": True, "file_deleted": True}
    assert moved_to_trash == [str(managed)] and not managed.exists()
    assert not track_exists(app, managed_id)


def test_a_trash_failure_keeps_the_row_and_the_file(app, fake_track_file, monkeypatch):
    path = fake_track_file()
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque")
    monkeypatch.setattr(trash, "move_to_trash", _boom_trash([]))

    with pytest.raises(trash.TrashError):
        with app.db() as conn:
            models.delete_track(conn, track_id, app.music_dir(), delete_file=True)

    assert path.exists() and track_exists(app, track_id)


def test_the_delete_route_answers_trash_failed(app, client, fake_track_file, monkeypatch):
    path = fake_track_file()
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque")
    monkeypatch.setattr(trash, "move_to_trash", _boom_trash([]))

    status, body = client.delete(f"/api/tracks/{track_id}?delete_file=1")

    assert status == 500
    assert body["error"] == {"code": "trash_failed", "message": MESSAGE_CORBEILLE}
    assert path.exists()
    assert client.get(f"/api/tracks/{track_id}")[0] == 200


def test_the_bulk_delete_route_answers_trash_failed(app, client, fake_track_file, monkeypatch):
    path = fake_track_file()
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque")
    monkeypatch.setattr(trash, "move_to_trash", _boom_trash([]))

    status, body = client.post("/api/tracks/delete", {"ids": [track_id], "delete_file": True})

    assert status == 500 and body["error"]["code"] == "trash_failed"
    assert path.exists() and track_exists(app, track_id)


def test_a_bulk_delete_stopped_midway_says_how_many_already_left(app, client, fake_track_file,
                                                                 monkeypatch):
    """La corbeille ne se vide pas par programme : on ne prétend pas que rien n’est parti."""
    first, second = fake_track_file("un.m4a"), fake_track_file("deux.m4a")
    first_id = add_track(app, first, "Un", "Groupe", "Disque")
    second_id = add_track(app, second, "Deux", "Groupe", "Disque")
    calls: list[str] = []

    def trash_once(path):
        calls.append(str(path))
        if len(calls) > 1:
            raise trash.TrashError(MESSAGE_CORBEILLE)
        Path(path).unlink()

    monkeypatch.setattr(trash, "move_to_trash", trash_once)

    status, body = client.post("/api/tracks/delete", {"ids": [first_id, second_id], "delete_file": True})

    assert status == 500 and body["error"]["code"] == "trash_failed"
    assert body["error"]["message"] == ("1 morceau est déjà parti dans la corbeille. Le suivant n’a pas "
                                        "pu y aller : la suppression s’est arrêtée là.")
    assert body["error"]["deleted"] == 1
    assert not track_exists(app, first_id)
    assert second.exists() and track_exists(app, second_id)


def test_deleting_an_album_sends_every_file_to_the_trash(app, client, fake_track_file, moved_to_trash):
    paths = [fake_track_file("un.m4a"), fake_track_file("deux.m4a")]
    for n, path in enumerate(paths):
        add_track(app, path, f"Titre {n}", "Groupe", "Disque")
    with app.db() as conn:
        album_id = conn.execute("SELECT id FROM albums").fetchone()[0]

    status, body = client.delete(f"/api/albums/{album_id}?delete_file=1")

    assert status == 200 and body["deleted"] == 2 and body["files"] == 2
    assert sorted(moved_to_trash) == sorted(str(p) for p in paths)
    assert not any(p.exists() for p in paths) and count_tracks(app) == 0


def test_an_album_trash_failure_keeps_the_failed_row_and_the_album(app, client, fake_track_file,
                                                                   monkeypatch):
    good = fake_track_file("un.m4a")
    bad = fake_track_file("deux.m4a")
    good_id = add_track(app, good, "Titre 0", "Groupe", "Disque")
    bad_id = add_track(app, bad, "Titre 1", "Groupe", "Disque")
    with app.db() as conn:
        album_id = conn.execute("SELECT id FROM albums").fetchone()[0]

    def half_refusing(path):
        if Path(path) == bad:
            raise trash.TrashError(MESSAGE_CORBEILLE)
        Path(path).unlink()

    monkeypatch.setattr(trash, "move_to_trash", half_refusing)

    status, body = client.delete(f"/api/albums/{album_id}?delete_file=1")

    assert status == 500 and body["error"]["code"] == "trash_failed"
    # Le morceau refusé garde sa ligne et son fichier ; l'autre est parti ; l'album reste.
    assert track_exists(app, bad_id) and bad.exists()
    assert not track_exists(app, good_id) and not good.exists()
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM albums WHERE id = ?", (album_id,)).fetchone()[0] == 1


def test_the_retention_sends_the_file_to_the_trash(app, fake_track_file, moved_to_trash):
    from datetime import datetime, timedelta, timezone

    from melos import follows

    path = fake_track_file("vieux.m4a")
    old = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m-%dT%H:%M:%SZ")
    track_id = add_track(app, path, "Vieux", "Artiste Radar", source="radar", added_at=old)

    follows.apply_retention(app)

    assert moved_to_trash == [str(path)]
    assert not path.exists() and not track_exists(app, track_id)


def test_a_refused_trash_does_not_stop_the_retention(app, fake_track_file, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from melos import follows

    kept = fake_track_file("garde.m4a")
    old = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m-%dT%H:%M:%SZ")
    kept_id = add_track(app, kept, "Garde", "Artiste Radar", source="radar", added_at=old)
    monkeypatch.setattr(trash, "move_to_trash", _boom_trash([]))

    assert follows.apply_retention(app) == {"deleted": 0, "kept_liked": 0, "trash_deleted": 0}
    assert track_exists(app, kept_id) and kept.exists()


# ---------------------------------------------------------------- A2, téléchargement interrompu

def test_a_stale_partial_file_is_removed_at_startup(app):
    workdir(app).mkdir(parents=True)
    (workdir(app) / "3-NPdgPZ0u3zQ.m4a").write_bytes(b"start of a track")
    (workdir(app) / "3-NPdgPZ0u3zQ.m4a.part").write_bytes(b"half")

    assert downloader.cleanup_workdir(app) == 2
    assert list(workdir(app).iterdir()) == []


def test_startup_requeues_a_job_left_running_and_clears_the_partials(app):
    job = make_job(app)
    with app.db() as conn:
        dlqueue.update_download(conn, job, status="downloading", progress=0.4)
    workdir(app).mkdir(parents=True)
    (workdir(app) / f"{job}-{VIDEO}.m4a.part").write_bytes(b"half")

    assert downloader.prepare_startup(app) == {"removed": 1, "requeued": 1}

    row = job_row(app, job)
    assert row["status"] == "queued" and row["progress"] == 0
    assert list(workdir(app).iterdir()) == []


def test_a_partial_file_never_enters_the_library(app, monkeypatch, no_cover):
    def half_written(app_, video_id, target_stem, progress):
        part = Path(str(target_stem) + ".m4a.part")
        part.write_bytes(b"half a track")
        raise RuntimeError("connexion coupée")

    monkeypatch.setattr(downloader, "download_audio", half_written)
    job = make_job(app)

    downloader.process(app, job)

    assert job_row(app, job)["status"] == "error"
    assert count_tracks(app) == 0
    assert list(workdir(app).iterdir()) == []


def test_a_stale_partial_at_startup_stays_out_of_the_library(app):
    make_job(app)
    workdir(app).mkdir(parents=True)
    (workdir(app) / f"1-{VIDEO}.m4a.part").write_bytes(b"reste")

    downloader.prepare_startup(app)

    assert count_tracks(app) == 0
    assert list(workdir(app).iterdir()) == []


# ---------------------------------------------------------------- A3, disque plein

def test_a_full_disk_refuses_the_job_before_downloading(app, monkeypatch, no_cover):
    calls: list[str] = []
    monkeypatch.setattr(downloader, "download_audio",
                        lambda *a, **k: calls.append("download") or "/tmp/x.m4a")
    monkeypatch.setattr(downloader.shutil, "disk_usage",
                        lambda path: SimpleNamespace(total=1_000_000_000, used=950_000_000,
                                                     free=50_000_000))
    job = make_job(app)

    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "error"
    assert row["error"] == ("Le disque du Mac est presque plein (il reste 50 Mo). "
                            "Libère de la place, puis relance le téléchargement.")
    assert calls == [] and count_tracks(app) == 0


def test_enospc_during_the_download_cleans_the_partial(app, monkeypatch, no_cover):
    def full(app_, video_id, target_stem, progress):
        Path(str(target_stem) + ".m4a.part").write_bytes(b"half")
        error = OSError(errno.ENOSPC, "No space left on device")
        raise RuntimeError("ERROR: unable to write data") from error

    # Assez de place pour commencer, plus assez quand l'écriture casse : le message dit l'état réel.
    frees = iter([500_000_000, 3_000_000, 3_000_000])
    monkeypatch.setattr(downloader, "download_audio", full)
    monkeypatch.setattr(downloader.shutil, "disk_usage",
                        lambda path: SimpleNamespace(total=1_000_000_000, used=1, free=next(frees)))
    job = make_job(app)

    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "error"
    assert row["error"] == ("Le disque du Mac est presque plein (il reste 3 Mo). "
                            "Libère de la place, puis relance le téléchargement.")
    assert count_tracks(app) == 0
    assert list(workdir(app).iterdir()) == []


def test_is_no_space_reads_through_the_exception_chain():
    wrapped = RuntimeError("téléchargement")
    wrapped.__cause__ = OSError(errno.ENOSPC, "No space left on device")
    assert downloader.is_no_space(wrapped) is True
    assert downloader.is_no_space(OSError(errno.ENOSPC, "No space left on device")) is True
    assert downloader.is_no_space(RuntimeError("Connexion perdue")) is False
    assert downloader.is_no_space(None) is False


# ---------------------------------------------------------------- A3, fichier illisible

def test_a_corrupt_download_is_deleted_and_refused(app, monkeypatch, no_cover):
    def corrupt(app_, video_id, target_stem, progress):
        path = Path(str(target_stem) + ".m4a")
        path.write_bytes(bytes(range(64)))  # ni ftyp, ni moov : ce n'est pas de l'audio
        return str(path)

    monkeypatch.setattr(downloader, "download_audio", corrupt)
    job = make_job(app)

    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "error"
    assert row["error"] == "Le fichier reçu est illisible. Rien n’a été gardé."
    assert row["track_id"] is None
    assert count_tracks(app) == 0
    assert list(workdir(app).iterdir()) == []
    assert [p.name for p in app.music_dir().iterdir()] == [downloader.TEMP_DIR_NAME]


def test_a_file_that_does_not_open_in_mutagen_is_refused(app, monkeypatch, no_cover):
    def truncated(app_, video_id, target_stem, progress):
        path = Path(str(target_stem) + ".m4a")
        path.write_bytes(b"\x00\x00\x00\x18ftypM4A ")  # un en-tête, puis rien
        return str(path)

    monkeypatch.setattr(downloader, "download_audio", truncated)
    job = make_job(app)

    downloader.process(app, job)

    assert job_row(app, job)["error"] == "Le fichier reçu est illisible. Rien n’a été gardé."
    assert count_tracks(app) == 0
