"""Permanent-server hygiene: SQLite PRAGMAs, cover eviction, log rotation."""
from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path

from conftest import FIXTURES, add_track
from melos import covers, db, server


# ---------------------------------------------------------------- SQLite

def test_new_database_sets_wal_pragmas(tmp_path):
    path = tmp_path / "melos.db"
    db.init(path)
    with db.connect(path) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA wal_autocheckpoint").fetchone()[0] == 512
        assert conn.execute("PRAGMA journal_size_limit").fetchone()[0] == 16 * 1024 * 1024
        assert conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    assert db.WAL_AUTOCHECKPOINT == 512
    assert db.JOURNAL_SIZE_LIMIT == 16 * 1024 * 1024


def test_quick_check_logs_its_result(tmp_path, caplog):
    path = tmp_path / "melos.db"
    db.init(path)
    with caplog.at_level(logging.INFO, logger="melos.db"):
        db._check_integrity_worker(str(path))
    assert any("intégrité" in record.getMessage() for record in caplog.records)


# ---------------------------------------------------------------- covers

def _cover_file(directory: Path, name: str, size: int, age_seconds: float) -> Path:
    path = directory / name
    path.write_bytes(b"x" * size)
    stamp = time.time() - age_seconds
    os.utime(path, (stamp, stamp))
    return path


def test_cover_eviction_removes_oldest_first(tmp_path):
    folder = tmp_path / "covers"
    folder.mkdir()
    oldest = _cover_file(folder, "a" * 20 + ".jpg", 100, 4000)
    older = _cover_file(folder, "b" * 20 + ".jpg", 100, 3000)
    recent = _cover_file(folder, "c" * 20 + ".jpg", 100, 1)
    foreign = folder / "notes.txt"
    foreign.write_text("pas une pochette")

    deleted = covers.prune_covers(folder, (), limit_bytes=150)

    assert deleted == [oldest.name, older.name]
    assert not oldest.exists() and not older.exists()
    assert recent.exists()
    assert foreign.exists()
    assert covers.COVER_CACHE_LIMIT_BYTES == 500 * 1024 * 1024


def test_cover_eviction_never_removes_a_referenced_cover(app, tmp_path):
    audio = tmp_path / "a.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", audio)
    referenced = _cover_file(app.config.covers_dir, "a" * 20 + ".jpg", 100, 3000)
    track_id = add_track(app, audio, "Aube", "Les Fixtures", cover=referenced.name)
    assert track_id
    oldest = _cover_file(app.config.covers_dir, "b" * 20 + ".jpg", 100, 5000)
    older = _cover_file(app.config.covers_dir, "c" * 20 + ".jpg", 100, 4000)
    recent = _cover_file(app.config.covers_dir, "d" * 20 + ".jpg", 100, 1)
    with app.db() as conn:
        db.set_setting(conn, covers.COVERS_LIMIT_SETTING, 250)

    deleted = covers.prune_library_covers(app)

    assert sorted(deleted) == sorted([oldest.name, older.name])
    assert referenced.exists()
    assert recent.exists()


# ---------------------------------------------------------------- journal

def test_log_rotation_keeps_three_backups(tmp_path):
    logfile = tmp_path / "melos.log"
    logger = logging.getLogger("melos.test.rotation")
    logger.propagate = False
    logger.setLevel(logging.INFO)
    handler = server.make_file_handler(logfile, max_bytes=300, backup_count=3)
    logger.addHandler(handler)
    try:
        for index in range(200):
            logger.info("ligne %03d %s", index, "x" * 40)
            if (tmp_path / "melos.log.2").exists():
                break
    finally:
        handler.close()
        logger.removeHandler(handler)

    assert server.LOG_MAX_BYTES == 5 * 1024 * 1024
    assert server.LOG_BACKUP_COUNT == 3
    assert logfile.exists()
    assert (tmp_path / "melos.log.1").exists()
    assert (tmp_path / "melos.log.2").exists()  # two rollovers happened
    assert not (tmp_path / "melos.log.3").exists()
