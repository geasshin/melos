"""Tests unitaires de melos/cloud_sync.py (aucun réseau, fixtures jetables)."""
from __future__ import annotations

import json
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from melos import cloud_sync


class FakeCloudClient:
    def __init__(self, used_bytes: int = 0, quota_bytes: int = 9_500_000_000, existing_keys: set[str] | None = None):
        self.used_bytes = used_bytes
        self.quota_bytes = quota_bytes
        self.existing_keys = set(existing_keys or set())
        self.uploaded_tracks: list[tuple[str, int]] = []
        self.uploaded_covers: list[str] = []
        self.imports: list[dict] = []
        self.upserted: list[dict] = []
        self.updates: list[tuple[int, dict]] = []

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

    def upsert_track(self, payload: dict):
        self.upserted.append(payload)
        return {"ok": True, "track_id": 1}

    def update_download(self, did: int, payload: dict):
        self.updates.append((did, payload))
        return {"ok": True}


def _seed_legacy_db(tmp_path: Path) -> tuple[Path, Path, Path]:
    db_path = tmp_path / "melos.db"
    covers_dir = tmp_path / "covers"
    music_dir = tmp_path / "music"
    covers_dir.mkdir()
    music_dir.mkdir()

    audio_file = music_dir / "track1.m4a"
    audio_file.write_bytes(b"\x00\x00\x00\x18ftypM4A " + b"x" * 1000)
    cover_file = covers_dir / "abcdef1234567890abcd.jpg"
    cover_file.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 64)

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE artists (
                id INTEGER PRIMARY KEY, name TEXT, name_key TEXT, image TEXT,
                deezer_id INTEGER, liked INTEGER DEFAULT 0, liked_at TEXT,
                last_release_date TEXT, created_at TEXT
            );
            CREATE TABLE albums (
                id INTEGER PRIMARY KEY, title TEXT, title_key TEXT, artist_id INTEGER,
                year INTEGER, cover TEXT, cover_locked INTEGER DEFAULT 0,
                deezer_id INTEGER, liked INTEGER DEFAULT 0, liked_at TEXT, created_at TEXT
            );
            CREATE TABLE album_credits (
                album_id INTEGER, artist_id INTEGER, position INTEGER DEFAULT 0
            );
            CREATE TABLE tracks (
                id INTEGER PRIMARY KEY, title TEXT, artist_id INTEGER, album_id INTEGER,
                track_no INTEGER, disc_no INTEGER, duration REAL, year INTEGER, isrc TEXT,
                yt_id TEXT, deezer_id INTEGER, path TEXT, size INTEGER, mime TEXT,
                cover TEXT, source TEXT, managed INTEGER DEFAULT 0, liked INTEGER DEFAULT 0,
                liked_at TEXT, muted INTEGER DEFAULT 0, added_at TEXT, removed_at TEXT,
                last_played_at TEXT, play_count INTEGER DEFAULT 0, loudness REAL, loudness_at TEXT
            );
            CREATE TABLE playlists (
                id INTEGER PRIMARY KEY, name TEXT, kind TEXT, image TEXT,
                created_at TEXT, updated_at TEXT
            );
            CREATE TABLE playlist_tracks (
                playlist_id INTEGER, track_id INTEGER, position INTEGER, added_at TEXT
            );
            CREATE TABLE custom_mixes (id INTEGER PRIMARY KEY, name TEXT, image TEXT, created_at TEXT);
            CREATE TABLE custom_mix_artists (mix_id INTEGER, artist_id INTEGER);
            CREATE TABLE plays (id INTEGER PRIMARY KEY, track_id INTEGER, played_at TEXT, source TEXT, duration REAL);
            """
        )
        ts = "2027-01-01T10:00:00Z"
        conn.execute("INSERT INTO artists (id, name, name_key, created_at, liked) VALUES (1, 'Artiste', 'artiste', ?, 1)", (ts,))
        conn.execute("INSERT INTO albums (id, title, title_key, artist_id, cover, created_at, liked) VALUES (1, 'Album', 'album', 1, ?, ?, 1)", (cover_file.name, ts))
        conn.execute(
            """INSERT INTO tracks (id, title, artist_id, album_id, path, size, mime, cover, source, managed, liked, added_at)
               VALUES (1, 'Morceau', 1, 1, ?, ?, 'audio/mp4', ?, 'search', 1, 1, ?)""",
            (str(audio_file), audio_file.stat().st_size, cover_file.name, ts),
        )
        conn.execute(
            """INSERT INTO tracks (id, title, artist_id, album_id, path, size, mime, source, managed, liked, added_at)
               VALUES (2, 'Passage', 1, 1, ?, 500, 'audio/mp4', 'search', 1, 0, ?)""",
            (str(music_dir / "missing.m4a"), ts),
        )
        conn.commit()
    finally:
        conn.close()
    return db_path, covers_dir, audio_file


def test_load_config_reads_file_and_env_override(tmp_path: Path, monkeypatch):
    cfg = tmp_path / "cloud.json"
    cfg.write_text(json.dumps({"url": "https://example.workers.dev/", "token": "tok-file"}), encoding="utf-8")
    monkeypatch.delenv("MELOS_CLOUD_URL", raising=False)
    monkeypatch.delenv("MELOS_SYNC_TOKEN", raising=False)

    assert cloud_sync.load_config(config_path=cfg) == ("https://example.workers.dev", "tok-file")

    monkeypatch.setenv("MELOS_CLOUD_URL", "https://override.workers.dev/")
    monkeypatch.setenv("MELOS_SYNC_TOKEN", "tok-env")
    assert cloud_sync.load_config(config_path=cfg) == ("https://override.workers.dev", "tok-env")


def test_load_config_rejects_missing_values(tmp_path: Path, monkeypatch):
    missing = tmp_path / "absent.json"
    monkeypatch.delenv("MELOS_CLOUD_URL", raising=False)
    monkeypatch.delenv("MELOS_SYNC_TOKEN", raising=False)
    with pytest.raises(cloud_sync.SyncError, match="MELOS_CLOUD_URL"):
        cloud_sync.load_config(config_path=missing)

    partial = tmp_path / "partial.json"
    partial.write_text(json.dumps({"url": "https://example.workers.dev"}), encoding="utf-8")
    with pytest.raises(cloud_sync.SyncError, match="MELOS_SYNC_TOKEN"):
        cloud_sync.load_config(config_path=partial)


def test_quota_guard_blocks_overflow():
    with pytest.raises(cloud_sync.SyncError, match="Plafond de sécurité R2"):
        cloud_sync.check_quota(9_400_000_000, 200_000_000, 9_500_000_000)


def test_migrate_dry_run_uploads_nothing(tmp_path: Path):
    db_path, covers_dir, _ = _seed_legacy_db(tmp_path)
    client = FakeCloudClient()
    res = cloud_sync.migrate_library(client, db_path, covers_dir, dry_run=True)
    assert res["dry_run"] is True
    assert res["tracks"] == 1
    assert res["covers"] == 1
    assert client.uploaded_tracks == []
    assert client.uploaded_covers == []
    assert client.imports == []


def test_migrate_uploads_and_is_resumable(tmp_path: Path):
    db_path, covers_dir, audio_file = _seed_legacy_db(tmp_path)
    client = FakeCloudClient()
    first = cloud_sync.migrate_library(client, db_path, covers_dir)
    assert first["uploaded_tracks"] == 1
    assert first["uploaded_covers"] == 1
    assert any("tracks" in p for p in client.imports)
    second = cloud_sync.migrate_library(client, db_path, covers_dir)
    assert second["uploaded_tracks"] == 0
    assert second["skipped_tracks"] == 1
    assert second["uploaded_covers"] == 0
    assert second["skipped_covers"] == 1
    assert audio_file.is_file()


def test_readonly_sqlite_refuses_writes(tmp_path: Path):
    db_path, _, _ = _seed_legacy_db(tmp_path)
    conn = cloud_sync.open_readonly_sqlite(db_path)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM tracks")
    finally:
        conn.close()


def test_backup_cloud_writes_snapshot_and_prunes(tmp_path: Path):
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


def test_push_files_skips_unsupported_and_uploads_playable(audio_dir: Path, tmp_path: Path):
    client = FakeCloudClient()
    res = cloud_sync.push_files(client, [audio_dir], covers_dir=tmp_path / "covers")
    assert res["pushed"] == 3  # m4a + mp3 + flac (.opus ignored)
    assert len(client.upserted) == 3
    assert len(client.uploaded_tracks) == 3
    assert all("loudness" in item for item in client.upserted)


def test_push_files_falls_back_to_folder_cover(tmp_path: Path, monkeypatch):
    from melos import loudness, tags

    album_dir = tmp_path / "album"
    album_dir.mkdir()
    audio_file = album_dir / "01.m4a"
    audio_file.write_bytes(b"\x00\x00\x00\x18ftypM4A " + b"x" * 100)
    (album_dir / "cover.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 64)

    monkeypatch.setattr(tags, "read_tags", lambda _p: {"title": "Track", "artist": "Artiste", "duration": 120.0})
    monkeypatch.setattr(tags, "extract_cover", lambda _p: None)
    monkeypatch.setattr(loudness, "measure", lambda _p, _f: -14.5)

    client = FakeCloudClient()
    res = cloud_sync.push_files(client, [album_dir], covers_dir=tmp_path / "covers")
    assert res["pushed"] == 1
    assert len(client.uploaded_covers) == 1
    assert client.upserted[0]["cover"] == client.uploaded_covers[0]


def test_resolve_job_candidates_direct_and_choice(tmp_path: Path):
    class FakeYTM:
        def __init__(self, items):
            self.items = items

        def search_songs(self, query, limit=15):
            return self.items

    class FakeDeezer:
        def reference_duration(self, title, artist, isrc=None):
            return 320

        def search_track(self, query, limit=3):
            return []

    ctx = cloud_sync.AgentContext(tmp_path / "work", tmp_path / "covers")
    ctx._deezer = FakeDeezer()
    ctx._ytm = FakeYTM([
        {
            "video_id": "abc123",
            "title": "One More Time",
            "artist": "Daft Punk",
            "artists": ["Daft Punk"],
            "album": "Discovery",
            "duration": 320,
            "video_type": "ATV",
            "thumbnail": "https://lh3.googleusercontent.com/x=w544-h544",
            "year": 2001,
        }
    ])
    direct = cloud_sync.resolve_job_candidates(ctx, {"title": "One More Time", "artist": "Daft Punk"})
    assert direct["needs_choice"] is False
    assert direct["best"]["video_id"] == "abc123"

    ctx._ytm = FakeYTM([
        {"video_id": "v1", "title": "One More Time", "artist": "Daft Punk", "artists": ["Daft Punk"], "album": "Discovery", "duration": 320, "video_type": "OMV"},
        {"video_id": "v2", "title": "One More Time", "artist": "Daft Punk", "artists": ["Daft Punk"], "album": "Discovery", "duration": 324, "video_type": "ATV"},
    ])
    # Near-tie (OMV +4/+12 vs ATV +8/+6 -> 2-point gap) with different video_id triggers needs_choice
    choice = cloud_sync.resolve_job_candidates(ctx, {"title": "One More Time", "artist": "Daft Punk"})
    assert choice["needs_choice"] is True
    assert len(choice["candidates"]) == 2

    ctx._ytm = FakeYTM([])
    empty = cloud_sync.resolve_job_candidates(ctx, {"title": "Unknown", "artist": "Nobody"})
    assert empty["best"] is None
    assert empty["candidates"] == []


def test_run_agent_job_uploads_cleans_up_and_reports_errors(tmp_path: Path, monkeypatch):
    from melos import audio, covers, downloader, loudness, tags

    ctx = cloud_sync.AgentContext(tmp_path / "work", tmp_path / "covers")
    ctx._tools = {"ffmpeg": None, "avconvert": None, "js_runtime": None}
    client = FakeCloudClient()

    def fake_download(_ctx, video_id, target_stem, progress):
        out = Path(f"{target_stem}.m4a")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x00\x00\x00\x18ftypM4A " + b"a" * 200)
        progress(0.5)
        return str(out)

    monkeypatch.setattr(downloader, "download_audio", fake_download)
    monkeypatch.setattr(audio, "is_ios_playable", lambda _p: True)
    monkeypatch.setattr(audio, "ensure_standard_m4a", lambda _p, ffmpeg=None, avconvert=None: None)
    monkeypatch.setattr(tags, "read_tags", lambda _p: {"duration": 180.0})
    monkeypatch.setattr(loudness, "measure", lambda _p, _f: -14.2)
    monkeypatch.setattr(covers, "save_remote_cover", lambda _d, _u: (None, None))

    ok = cloud_sync._run_agent_job(
        client,
        {"id": 7, "video_id": "vid7", "title": "Song", "artist": "Artist", "source": "search", "liked": True},
        ctx,
    )
    assert ok is True
    assert len(client.uploaded_tracks) == 1
    assert len(client.upserted) == 1
    assert client.upserted[0]["download_id"] == 7
    assert not (ctx.music_dir / "job-7.m4a").exists()
    assert any(u[1].get("status") == "downloading" for u in client.updates)

    # Error with bot block returns False to stop remaining jobs in the cycle
    def fake_bot(*_args, **_kwargs):
        raise RuntimeError("Sign in to confirm you're not a bot")

    client2 = FakeCloudClient()
    monkeypatch.setattr(downloader, "download_audio", fake_bot)
    keep_going = cloud_sync._run_agent_job(client2, {"id": 8, "video_id": "vid8", "title": "Blocked"}, ctx)
    assert keep_going is False
    assert client2.updates[-1][1]["status"] == "error"
    assert "vérification" in client2.updates[-1][1]["error"]


def test_cloud_sync_imports_stay_light():
    code = (
        "import sys; import melos.cloud_sync; "
        "heavy = [m for m in ('mutagen', 'yt_dlp', 'ytmusicapi', 'melos.audio', 'melos.covers', 'melos.loudness', 'melos.tags', 'melos.downloader', 'melos.scoring') if m in sys.modules]; "
        "assert not heavy, f'heavy imports loaded at idle: {heavy}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
