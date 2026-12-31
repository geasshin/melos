"""Tests unitaires de melos/cloud_sync.py (aucun réseau, bibliothèque jetable)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from melos import cloud_sync, db


class FakeCloudClient:
    def __init__(self, used_bytes: int = 0, quota_bytes: int = 9_500_000_000, existing_keys: set[str] | None = None):
        self.used_bytes = used_bytes
        self.quota_bytes = quota_bytes
        self.existing_keys = set(existing_keys or set())
        self.uploaded_tracks: list[tuple[str, int]] = []
        self.uploaded_covers: list[str] = []
        self.imports: list[dict] = []

    def status(self):
        return {
            "used_bytes": self.used_bytes,
            "quota_bytes": self.quota_bytes,
            "remaining_bytes": max(0, self.quota_bytes - self.used_bytes),
        }

    def media_keys(self, prefix: str = ""):
        return {k for k in self.existing_keys if k.startswith(prefix)}

    def upload_track(self, r2_key: str, file_path: Path, content_type: str = "audio/mp4"):
        self.uploaded_tracks.append((r2_key, file_path.stat().st_size))
        self.existing_keys.add(r2_key)
        return {"ok": True, "key": r2_key}

    def upload_cover(self, name: str, file_path: Path):
        self.uploaded_covers.append(name)
        self.existing_keys.add(f"covers/{name}")
        return {"ok": True, "key": f"covers/{name}"}

    def import_db(self, payload: dict):
        self.imports.append(payload)
        return {"ok": True}


def _seed_db(tmp_path: Path) -> tuple[Path, Path, Path]:
    db_path = tmp_path / "melos.db"
    covers_dir = tmp_path / "covers"
    music_dir = tmp_path / "music"
    covers_dir.mkdir()
    music_dir.mkdir()
    db.init(db_path)

    audio_file = music_dir / "track1.m4a"
    audio_file.write_bytes(b"\x00\x00\x00\x18ftypM4A " + b"x" * 1000)
    cover_file = covers_dir / "abcdef1234567890abcd.jpg"
    cover_file.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 64)

    with db.connect(db_path) as conn:
        aid = conn.execute(
            "INSERT INTO artists (name, name_key, created_at, liked) VALUES ('Artiste', 'artiste', ?, 1)",
            (db.now_iso(),),
        ).lastrowid
        alid = conn.execute(
            "INSERT INTO albums (title, title_key, artist_id, cover, created_at, liked) VALUES ('Album', 'album', ?, ?, ?, 1)",
            (aid, cover_file.name, db.now_iso()),
        ).lastrowid
        conn.execute(
            """INSERT INTO tracks (title, artist_id, album_id, path, size, mime, cover, source, managed, liked, added_at)
               VALUES ('Morceau', ?, ?, ?, ?, 'audio/mp4', ?, 'search', 1, 1, ?)""",
            (aid, alid, str(audio_file), audio_file.stat().st_size, cover_file.name, db.now_iso()),
        )
        # Unliked transient track should be skipped by default
        conn.execute(
            """INSERT INTO tracks (title, artist_id, album_id, path, size, mime, source, managed, liked, added_at)
               VALUES ('Passage', ?, ?, ?, 500, 'audio/mp4', 'search', 1, 0, ?)""",
            (aid, alid, str(music_dir / "missing.m4a"), db.now_iso()),
        )
    return db_path, covers_dir, audio_file


def test_quota_guard_blocks_overflow():
    with pytest.raises(cloud_sync.SyncError, match="Plafond de sécurité R2"):
        cloud_sync.check_quota(9_400_000_000, 200_000_000, 9_500_000_000)


def test_migrate_dry_run_uploads_nothing(tmp_path: Path):
    db_path, covers_dir, _ = _seed_db(tmp_path)
    client = FakeCloudClient()
    res = cloud_sync.migrate_library(client, db_path, covers_dir, dry_run=True)
    assert res["dry_run"] is True
    assert res["tracks"] == 1
    assert res["covers"] == 1
    assert client.uploaded_tracks == []
    assert client.uploaded_covers == []
    assert client.imports == []


def test_migrate_uploads_and_is_resumable(tmp_path: Path):
    db_path, covers_dir, audio_file = _seed_db(tmp_path)
    client = FakeCloudClient()
    first = cloud_sync.migrate_library(client, db_path, covers_dir)
    assert first["uploaded_tracks"] == 1
    assert first["uploaded_covers"] == 1
    assert any("tracks" in p for p in client.imports)
    # Re-running skips already-uploaded R2 objects
    second = cloud_sync.migrate_library(client, db_path, covers_dir)
    assert second["uploaded_tracks"] == 0
    assert second["skipped_tracks"] == 1
    assert second["uploaded_covers"] == 0
    assert second["skipped_covers"] == 1
    # Local file untouched
    assert audio_file.is_file()


def test_readonly_sqlite_refuses_writes(tmp_path: Path):
    db_path, _, _ = _seed_db(tmp_path)
    conn = cloud_sync.open_readonly_sqlite(db_path)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM tracks")
    finally:
        conn.close()


def test_backup_cloud_writes_snapshot_and_prunes(tmp_path: Path):
    import json
    import stat

    class BackupClient(FakeCloudClient):
        def export_db(self):
            return {
                "exported_at": "2026-12-31T22:00:00Z",
                "schema_version": 20,
                "tables": {"tracks": [{"id": 1, "title": "A"}], "artists": [{"id": 1, "name": "B"}]},
            }

    out_dir = tmp_path / "backups"
    out_dir.mkdir()
    (out_dir / "melos-cloud-backup-20260101-000000.json").write_text("{}")
    (out_dir / "melos-cloud-backup-20260102-000000.json").write_text("{}")

    res = cloud_sync.backup_cloud(BackupClient(), out_dir=out_dir, keep=2)
    saved = Path(res["file"])
    assert saved.is_file()
    assert res["counts"] == {"tracks": 1, "artists": 1}
    assert res["pruned"] == 1
    assert len(list(out_dir.glob("melos-cloud-backup-*.json"))) == 2
    assert json.loads(saved.read_text(encoding="utf-8"))["schema_version"] == 20
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600


def test_cloud_sync_imports_stay_light():
    import subprocess
    import sys

    code = (
        "import sys; import melos.cloud_sync; "
        "heavy = [m for m in ('mutagen', 'yt_dlp', 'ytmusicapi', 'melos.audio', 'melos.covers', 'melos.loudness', 'melos.tags') if m in sys.modules]; "
        "assert not heavy, f'heavy imports loaded at idle: {heavy}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
