"""Sauvegarde : une archive datée garde la base et les pochettes, jamais l’audio.

Chaque test part de la bibliothèque jetable de conftest : aucune écriture dans les vraies
données, aucun réseau. La restauration n’existe pas dans le code, elle se fait à la main ;
ce qui se teste ici, c’est ce que l’archive contient et ce que `inspect` refuse.
"""
from __future__ import annotations

import json
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import melos
from conftest import add_track
from melos import backup


@pytest.fixture()
def library(app, tmp_path):
    for name, title in (("t1", "Aube"), ("t2", "Brume"), ("t3", "Cime")):
        add_track(app, tmp_path / f"{name}.m4a", title, "Alpha")
    (app.config.covers_dir / "aube.jpg").write_bytes(b"\xff\xd8\xffcover")
    return app


def extract_database(archive: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extract(backup.DATABASE_NAME, destination)
    return destination / backup.DATABASE_NAME


# ---------------------------------------------------------------- export

def test_export_writes_a_dated_archive_with_the_database_and_a_manifest(library):
    archive = backup.export(library)

    assert archive.parent == library.config.data_dir / "backups"
    assert archive.name.startswith("melos-") and archive.suffix == ".zip"

    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read(backup.MANIFEST_NAME))

    assert {backup.DATABASE_NAME, backup.MANIFEST_NAME, "covers/aube.jpg"} <= names
    assert manifest["format"] == backup.FORMAT
    assert manifest["format_version"] == backup.MANIFEST_VERSION
    assert manifest["app_version"] == melos.__version__
    assert manifest["created_at"].endswith("Z")
    assert manifest["tracks"] == 3
    assert manifest["covers"] == 1
    assert manifest["database"] == backup.DATABASE_NAME
    # aucun fichier temporaire ne survit à l’export
    assert [p.name for p in archive.parent.iterdir()] == [archive.name]


def test_export_copies_the_library_and_leaves_audio_out(library, tmp_path):
    archive = backup.export(library)

    copied = extract_database(archive, tmp_path / "out")
    with sqlite3.connect(str(copied)) as conn:
        titles = [row[0] for row in conn.execute("SELECT title FROM tracks ORDER BY title")]
    assert titles == ["Aube", "Brume", "Cime"]

    with zipfile.ZipFile(archive) as zf:
        assert not any(name.endswith((".m4a", ".mp3", ".flac")) for name in zf.namelist())


def test_export_is_consistent_while_a_writer_holds_the_database(library, tmp_path):
    """Une écriture validée qui vit encore dans le WAL doit entrer dans l’archive, une écriture
    non validée doit en rester absente. Une simple copie du fichier melos.db raterait la première."""
    writer = sqlite3.connect(str(library.config.db_path), isolation_level=None)
    try:
        writer.execute("INSERT INTO artists (name, name_key, created_at) "
                       "VALUES ('Delta', 'delta', '2026-12-06T10:00:00Z')")
        writer.execute("BEGIN")
        writer.execute("INSERT INTO artists (name, name_key, created_at) "
                       "VALUES ('Pending', 'pending', '2026-12-06T10:00:00Z')")

        archive = backup.export(library)

        copied = extract_database(archive, tmp_path / "out")
        with sqlite3.connect(str(copied)) as conn:
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            names = {row[0] for row in conn.execute("SELECT name FROM artists")}
        assert "Delta" in names
        assert "Pending" not in names
    finally:
        writer.rollback()
        writer.close()


def test_two_exports_at_once_write_two_valid_archives(library):
    # deux requêtes POST simultanées ne doivent ni se partager un fichier temporaire
    # ni se réserver le même nom d’archive
    with ThreadPoolExecutor(max_workers=2) as pool:
        archives = list(pool.map(lambda _: backup.export(library), range(2)))

    assert len(set(archives)) == 2
    for archive in archives:
        assert backup.inspect(archive)["tracks"] == 3
    folder = library.config.data_dir / "backups"
    assert sorted(p.name for p in folder.iterdir()) == sorted(p.name for p in archives)


# ---------------------------------------------------------------- rétention

def test_prune_keeps_exactly_five_archives(library):
    created = [backup.export(library) for _ in range(7)]
    assert len(set(created)) == 7

    removed = backup.prune(library)

    folder = library.config.data_dir / "backups"
    remaining = sorted(path.name for path in folder.glob("melos-*.zip"))
    assert remaining == sorted(path.name for path in created[2:])
    assert sorted(path.name for path in removed) == sorted(path.name for path in created[:2])
    assert len(backup.listing(library)) == 5


def test_prune_on_an_empty_folder_removes_nothing(app):
    assert backup.prune(app) == []


# ---------------------------------------------------------------- inspection

def test_inspect_reads_a_valid_archive_without_restoring(library):
    archive = backup.export(library)

    manifest = backup.inspect(archive)

    assert manifest["tracks"] == 3
    assert manifest["app_version"] == melos.__version__
    assert archive.is_file()  # l’archive n’a pas été consommée


def test_inspect_refuses_an_archive_without_manifest(tmp_path):
    archive = tmp_path / "sans-manifeste.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(backup.DATABASE_NAME, b"SQLite format 3\x00")

    with pytest.raises(backup.BackupError) as err:
        backup.inspect(archive)

    assert "manifeste" in str(err.value)


def test_inspect_refuses_an_unknown_format_version(tmp_path):
    archive = tmp_path / "trop-recente.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(backup.MANIFEST_NAME, json.dumps({
            "format": backup.FORMAT, "format_version": 99, "app_version": "9.0.0",
            "created_at": "2026-12-06T10:00:00Z", "tracks": 3, "database": backup.DATABASE_NAME}))
        zf.writestr(backup.DATABASE_NAME, b"")

    with pytest.raises(backup.BackupError) as err:
        backup.inspect(archive)

    assert "99" in str(err.value) and "reconnu" in str(err.value)


def test_inspect_refuses_a_file_that_is_not_a_zip(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("bonjour", encoding="utf-8")

    with pytest.raises(backup.BackupError) as err:
        backup.inspect(path)

    assert "zip" in str(err.value)


def test_inspect_refuses_a_missing_file(tmp_path):
    with pytest.raises(backup.BackupError):
        backup.inspect(tmp_path / "absente.zip")


# ---------------------------------------------------------------- routes

def test_route_creates_then_lists_the_backup(client, library):
    status, created = client.post("/api/backup")
    assert status == 200
    archive = Path(created["archive"])
    assert archive.is_file()
    assert created["size"] == archive.stat().st_size
    assert created["created_at"] == backup.inspect(archive)["created_at"]

    status, payload = client.get("/api/backup")
    assert status == 200
    assert payload["items"] == [created]


def test_route_keeps_only_five_backups(client, library):
    for _ in range(6):
        assert client.post("/api/backup")[0] == 200

    status, payload = client.get("/api/backup")

    assert status == 200
    assert len(payload["items"]) == 5


def test_route_inspects_an_archive_and_refuses_a_bad_one(client, library, tmp_path):
    status, created = client.post("/api/backup")
    assert status == 200

    status, manifest = client.post("/api/backup/inspect", {"path": created["archive"]})
    assert status == 200
    assert manifest["tracks"] == 3

    bare = tmp_path / "sans-manifeste.zip"
    with zipfile.ZipFile(bare, "w") as zf:
        zf.writestr(backup.DATABASE_NAME, b"")
    status, payload = client.post("/api/backup/inspect", {"path": str(bare)})
    assert status == 422
    assert "manifeste" in payload["error"]["message"]

    status, payload = client.post("/api/backup/inspect", {})
    assert status == 422
    assert payload["error"]["code"] == "path_missing"
