"""Sauvegarde : une archive datée garde la base et les pochettes, jamais l’audio.

Chaque test part de la bibliothèque jetable de conftest : aucune écriture dans les vraies
données, aucun réseau. `verify` refuse une archive qu’on ne pourrait pas remettre en place,
`restore` la remet et écrit d’abord une archive de sécurité, et le planificateur décide quand
la sauvegarde hebdomadaire est due.
"""
from __future__ import annotations

import json
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import melos
from conftest import add_track
from melos import backup, db, dlqueue, scheduler, settings

T0 = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def library(app, tmp_path):
    for name, title in (("t1", "Aube"), ("t2", "Brume"), ("t3", "Cime")):
        add_track(app, tmp_path / f"{name}.m4a", title, "Alpha", "Premier")
    (app.config.covers_dir / "aube.jpg").write_bytes(b"\xff\xd8\xffcover")
    return app


def extract_database(archive: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extract(backup.DATABASE_NAME, destination)
    return destination / backup.DATABASE_NAME


def manifest(**overrides) -> dict:
    data = {"format": backup.FORMAT, "format_version": backup.MANIFEST_VERSION,
            "app_version": melos.__version__, "created_at": "2026-12-07T10:00:00Z",
            "tracks": 3, "covers": 0, "database": backup.DATABASE_NAME,
            "schema_version": db.SCHEMA_VERSION}
    data.update(overrides)
    return data


def write_archive(path: Path, *, manifest_data: dict | None = None, database: bytes | None = b"",
                  covers: dict[str, bytes] | None = None) -> Path:
    """Fabricate an archive member by member; `database=None` leaves the database out."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        if manifest_data is not None:
            zf.writestr(backup.MANIFEST_NAME, json.dumps(manifest_data))
        if database is not None:
            zf.writestr(backup.DATABASE_NAME, database)
        for name, data in (covers or {}).items():
            zf.writestr(f"covers/{name}", data)
    return path


def exported_database(library) -> bytes:
    """The database bytes of a fresh archive, to fabricate damaged or future variants."""
    with zipfile.ZipFile(backup.export(library)) as zf:
        return zf.read(backup.DATABASE_NAME)


def titles(app) -> list[str]:
    with app.db() as conn:
        return [row[0] for row in conn.execute("SELECT title FROM tracks ORDER BY title")]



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


# ---------------------------------------------------------------- vérification

def test_verify_describes_a_valid_archive(library):
    archive = backup.export(library)

    summary = backup.verify(archive)

    assert summary == {"created_at": backup.inspect(archive)["created_at"],
                       "version": melos.__version__, "tracks": 3, "albums": 1, "playlists": 1}


def test_verify_refuses_an_archive_without_a_manifest(library, tmp_path):
    archive = write_archive(tmp_path / "sans-manifeste.zip", database=exported_database(library))

    with pytest.raises(backup.BackupError) as err:
        backup.verify(archive)

    assert "manifeste" in str(err.value)


def test_verify_refuses_an_unknown_format(library, tmp_path):
    archive = write_archive(tmp_path / "format-inconnu.zip",
                            manifest_data=manifest(format_version=99),
                            database=exported_database(library))

    with pytest.raises(backup.BackupError) as err:
        backup.verify(archive)

    assert "99" in str(err.value) and "reconnu" in str(err.value)


def test_verify_refuses_an_archive_without_a_database(library, tmp_path):
    archive = write_archive(tmp_path / "sans-base.zip", manifest_data=manifest(), database=None)

    with pytest.raises(backup.BackupError) as err:
        backup.verify(archive)

    assert "base absente" in str(err.value)


def corrupted_database(path: Path) -> bytes:
    """A readable SQLite file whose integrity_check is not ok: two tables share a page."""
    with sqlite3.connect(str(path)) as conn:
        conn.executescript(
            "CREATE TABLE tracks (id INTEGER PRIMARY KEY, title TEXT);"
            "CREATE TABLE albums (id INTEGER PRIMARY KEY, title TEXT);"
            "CREATE TABLE playlists (id INTEGER PRIMARY KEY, name TEXT);"
            "INSERT INTO tracks VALUES (1, 'Aube');"
            "INSERT INTO albums VALUES (1, 'Premier');"
            "INSERT INTO playlists VALUES (1, 'Radar');")
        conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION}")
        albums_root = conn.execute(
            "SELECT rootpage FROM sqlite_schema WHERE name = 'albums'").fetchone()[0]
        conn.execute("PRAGMA writable_schema = ON")
        conn.execute("UPDATE sqlite_schema SET rootpage = ? WHERE name = 'tracks'", (albums_root,))
        conn.commit()
    return path.read_bytes()


def test_verify_refuses_a_damaged_database(library, tmp_path):
    archive = write_archive(tmp_path / "base-abimee.zip", manifest_data=manifest(),
                            database=corrupted_database(tmp_path / "corrompue.db"))

    with pytest.raises(backup.BackupError) as err:
        backup.verify(archive)

    assert "abîmée" in str(err.value)


def test_verify_refuses_a_database_from_a_newer_melos(library, tmp_path):
    future = tmp_path / "future.db"
    future.write_bytes(exported_database(library))
    with sqlite3.connect(str(future)) as conn:
        conn.execute("PRAGMA journal_mode = DELETE")  # la copie arrive marquée WAL, sans son -wal
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    archive = write_archive(tmp_path / "trop-recente.zip", manifest_data=manifest(),
                            database=future.read_bytes())

    with pytest.raises(backup.BackupError) as err:
        backup.verify(archive)

    assert str(err.value) == ("Cette sauvegarde vient d’une version plus récente de Melos. "
                              "Mets Melos à jour avant de la restaurer.")


def test_verify_refuses_missing_covers(library, tmp_path):
    archive = write_archive(tmp_path / "sans-pochettes.zip", manifest_data=manifest(covers=2),
                            database=exported_database(library))

    with pytest.raises(backup.BackupError) as err:
        backup.verify(archive)

    assert "pochettes" in str(err.value)


# ---------------------------------------------------------------- restauration

def test_restore_brings_the_library_back_to_the_archive(library):
    archive = backup.export(library)
    with library.db() as conn:
        conn.execute("UPDATE tracks SET title = 'Changé' WHERE title = 'Aube'")
        conn.execute("INSERT INTO artists (name, name_key, created_at) "
                     "VALUES ('Neuf', 'neuf', '2026-12-07T10:00:00Z')")

    result = backup.restore(library, archive.name)

    assert titles(library) == ["Aube", "Brume", "Cime"]
    with library.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM artists WHERE name = 'Neuf'").fetchone()[0] == 0
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert result["restored"] == {"created_at": backup.inspect(archive)["created_at"],
                                  "version": melos.__version__, "tracks": 3, "albums": 1,
                                  "playlists": 1}
    assert (library.config.data_dir / "backups" / result["safety"]).is_file()


def test_restore_writes_the_safety_archive_before_touching_anything(library, tmp_path):
    archive = backup.export(library)
    with library.db() as conn:
        conn.execute("UPDATE tracks SET title = 'Changé' WHERE title = 'Aube'")

    result = backup.restore(library, archive.name)

    safety = library.config.data_dir / "backups" / result["safety"]
    assert safety.is_file() and safety != archive
    copied = extract_database(safety, tmp_path / "securite")
    with sqlite3.connect(str(copied)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracks WHERE title = 'Changé'").fetchone()[0] == 1


def test_restore_puts_covers_back_and_keeps_the_others(library):
    archive = backup.export(library)
    cover = library.config.covers_dir / "aube.jpg"
    cover.write_bytes(b"changed")
    other = library.config.covers_dir / "autre.jpg"
    other.write_bytes(b"autre")

    backup.restore(library, archive.name)

    assert cover.read_bytes() == b"\xff\xd8\xffcover"
    assert other.read_bytes() == b"autre"


def test_restore_refuses_while_a_download_is_running(library):
    archive = backup.export(library)
    with library.db() as conn:
        dlqueue.create_download(conn, source="search", title="Aube", artist="Alpha",
                                status="downloading")

    with pytest.raises(backup.BackupError) as err:
        backup.restore(library, archive.name)

    assert err.value.status == 409
    assert "téléchargement" in str(err.value)
    assert len(backup.listing(library)) == 1  # aucune archive de sécurité n’a été écrite


def test_restore_refuses_a_name_outside_the_backup_folder(library, tmp_path):
    outside = tmp_path / "melos-20260101-000000.zip"
    outside.write_bytes(b"")
    for name in ("../melos-20260101-000000.zip", str(outside), "sous/dossier.zip"):
        with pytest.raises(backup.BackupError) as err:
            backup.restore(library, name)
        assert err.value.status == 400
        assert "invalide" in str(err.value)

    with pytest.raises(backup.BackupError) as err:
        backup.restore(library, "absente.zip")
    assert err.value.status == 404


# ---------------------------------------------------------------- route de restauration

def test_route_restores_an_archive(client, library):
    status, created = client.post("/api/backup")
    assert status == 200
    with library.db() as conn:
        conn.execute("UPDATE tracks SET title = 'Changé' WHERE title = 'Aube'")

    status, payload = client.post("/api/backup/restore", {"name": Path(created["archive"]).name})

    assert status == 200
    assert payload["restored"]["tracks"] == 3
    assert payload["safety"] != Path(created["archive"]).name
    assert titles(library) == ["Aube", "Brume", "Cime"]


def test_route_restore_maps_each_refusal(client, library):
    status, payload = client.post("/api/backup/restore", {"name": "absente.zip"})
    assert status == 404 and payload["error"]["code"] == "backup_not_found"

    status, payload = client.post("/api/backup/restore", {"name": "../melos-20260101-000000.zip"})
    assert status == 400 and payload["error"]["code"] == "backup_name_invalid"

    broken = library.config.data_dir / "backups" / "melos-20000101-000000.zip"
    write_archive(broken, manifest_data=manifest(covers=4))
    status, payload = client.post("/api/backup/restore", {"name": broken.name})
    assert status == 400 and "pochettes" in payload["error"]["message"]

    status, payload = client.post("/api/backup/restore", {})
    assert status == 422 and payload["error"]["code"] == "name_missing"


def test_route_restore_refuses_while_a_download_runs(client, library):
    status, created = client.post("/api/backup")
    assert status == 200
    with library.db() as conn:
        dlqueue.create_download(conn, source="search", title="Aube", artist="Alpha", status="queued")

    status, payload = client.post("/api/backup/restore", {"name": Path(created["archive"]).name})

    assert status == 409
    assert payload["error"]["code"] == "download_in_progress"


# ---------------------------------------------------------------- sauvegarde hebdomadaire

def test_auto_backup_setting_is_on_by_default_and_patched(client):
    status, payload = client.get("/api/settings")
    assert status == 200 and payload["auto_backup"] is True

    status, updated = client.patch("/api/settings", {"auto_backup": False})
    assert status == 200 and updated["auto_backup"] is False
    assert client.patch("/api/settings", {"auto_backup": True})[1]["auto_backup"] is True


def test_auto_backup_is_due_once_a_week(app):
    assert scheduler.backup_due(app, now=T0) is True
    assert scheduler.run_auto_backup(app, now=T0) is True

    assert scheduler.backup_due(app, now=T0 + timedelta(days=1)) is False
    assert scheduler.run_auto_backup(app, now=T0 + timedelta(days=1)) is False
    assert scheduler.backup_due(app, now=T0 + timedelta(days=7, minutes=1)) is True


def test_a_failed_auto_backup_waits_six_hours(app, monkeypatch):
    def boom(_app):
        raise OSError("disque plein")

    monkeypatch.setattr(backup, "export", boom)

    assert scheduler.run_auto_backup(app, now=T0) is True
    assert scheduler.backup_due(app, now=T0 + timedelta(hours=1)) is False
    assert scheduler.backup_due(app, now=T0 + timedelta(hours=5, minutes=59)) is False
    assert scheduler.backup_due(app, now=T0 + timedelta(hours=6, minutes=1)) is True


def test_auto_backup_can_be_turned_off(app):
    with app.db() as conn:
        db.set_setting(conn, settings.AUTO_BACKUP_SETTING, "0")

    assert scheduler.backup_due(app, now=T0) is False
    assert scheduler.run_auto_backup(app, now=T0) is False
    assert backup.listing(app) == []


def test_auto_backup_keeps_five_archives(app):
    for _ in range(6):
        backup.export(app)

    assert scheduler.run_auto_backup(app, now=T0) is True

    assert len(backup.listing(app)) == 5
