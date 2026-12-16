"""Un serveur qu’on laisse tourner des mois (16 décembre 2026, avant la 0.5).

Mesuré sur la vraie bibliothèque après dix jours : 536 Mo d’images distantes jamais purgées,
22 dossiers de mise à jour (1,8 Go) que le nettoyage ne savait pas effacer, des réponses expirées du
catalogue gardées sur disque et en mémoire, le journal écrit deux fois dont une copie qui ne tourne
pas, et une sauvegarde hebdomadaire qui pouvait échouer sans que l’écran le dise.
"""
from __future__ import annotations

import json
import logging
import os
import stat
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from melos import backup, cache_prune, notices, scheduler, server, service, updates
from melos.deezer import MEMORY_CACHE_MAX, DeezerClient

MO = 1024 * 1024
NOW = 1_800_000_000.0


def _file(path: Path, size: int, age_days: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (NOW - age_days * 86400, NOW - age_days * 86400))
    return path


# ---------------------------------------------------------------- images distantes

def test_old_images_go_and_the_cache_stays_under_its_ceiling(tmp_path):
    folder = tmp_path / "img"
    stale = _file(folder / "stale", 10, 61)
    old = [_file(folder / f"old{i}", MO, 30 + i) for i in range(5)]   # 30 à 34 jours
    fresh = [_file(folder / f"new{i}", MO, i) for i in range(3)]       # 0 à 2 jours

    result = cache_prune.prune_images(folder, max_bytes=4 * MO, now=NOW)

    assert not stale.exists()
    # Sous le plafond de 4 Mo : les plus anciennes partent d’abord, les récentes restent.
    assert all(p.exists() for p in fresh)
    assert [p.exists() for p in old] == [True, False, False, False, False]
    assert result["removed"] == 5


def test_an_image_served_again_is_kept(client, app):
    """Servir une image depuis le cache rafraîchit sa date : le ménage suit l’usage."""
    import hashlib
    remote = "https://i.ytimg.com/vi/abc/hqdefault.jpg"
    cached = app.config.cache_dir / "img" / hashlib.sha1(remote.encode()).hexdigest()
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(b"\xff\xd8\xff" + b"0" * 64)
    old = time.time() - 90 * 86400
    os.utime(cached, (old, old))
    assert client.get("/api/image?u=https%3A%2F%2Fi.ytimg.com%2Fvi%2Fabc%2Fhqdefault.jpg", raw=True)[0] == 200
    assert time.time() - cached.stat().st_mtime < 60


# ---------------------------------------------------------------- catalogue

def test_expired_catalogue_answers_leave_the_disk(tmp_path):
    folder = tmp_path / "deezer"
    folder.mkdir()
    (folder / "live.json").write_text(json.dumps({"expires_at": NOW + 60, "payload": {}}))
    (folder / "dead.json").write_text(json.dumps({"expires_at": NOW - 60, "payload": {}}))
    (folder / "broken.json").write_text("{")
    assert cache_prune.prune_deezer(folder, now=NOW)["removed"] == 2
    assert [p.name for p in folder.iterdir()] == ["live.json"]


def test_the_memory_cache_is_bounded(tmp_path):
    client = DeezerClient(cache_dir=tmp_path / "cache", enabled=True)
    for n in range(MEMORY_CACHE_MAX + 10):
        client._cache_put(f"k{n}", {"n": n}, ttl=3600 + n)
    assert len(client._memory) <= MEMORY_CACHE_MAX
    assert f"k{MEMORY_CACHE_MAX + 9}" in client._memory  # la dernière entrée reste


# ---------------------------------------------------------------- dossiers de mise à jour

def test_a_read_only_update_folder_is_removed(app):
    """Le bundle décompressé a des dossiers en lecture seule : rmtree(ignore_errors) n’y arrivait pas."""
    work = Path(app.config.cache_dir) / "melos-update-test"
    inner = work / "unpacked" / "Melos.app" / "Contents" / "Resources" / "server" / "melos"
    inner.mkdir(parents=True)
    (inner / "db.py").write_text("x")
    inner.chmod(stat.S_IRUSR | stat.S_IXUSR)
    old = time.time() - 7200
    os.utime(work, (old, old))
    try:
        updates.cleanup_workdirs(app)
        assert not work.exists()
    finally:
        if inner.exists():
            inner.chmod(0o700)


def test_the_daily_pass_runs_once_a_day(app, monkeypatch):
    calls = []
    monkeypatch.setattr(cache_prune, "prune_all", lambda a: calls.append(a) or {})
    sched = scheduler.Scheduler(app)
    sched._caches()
    sched._caches()
    assert len(calls) == 1


# ---------------------------------------------------------------- sauvegarde et journal

T0 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)


def test_a_failed_weekly_backup_is_told_once(app, monkeypatch):
    def boom(_app):
        raise OSError("disque plein")

    monkeypatch.setattr(backup, "export", boom)
    assert scheduler.run_auto_backup(app, now=T0) is True
    with app.db() as conn:
        assert [n["id"] for n in notices.list_notices(conn)] == [scheduler.BACKUP_FAILED_NOTICE]
        notices.ack(conn, scheduler.BACKUP_FAILED_NOTICE)
    # Le réessai six heures plus tard échoue aussi : l’écran ne le redit pas.
    assert scheduler.run_auto_backup(app, now=T0 + timedelta(hours=7)) is True
    with app.db() as conn:
        assert notices.list_notices(conn) == []


def test_stderr_keeps_only_warnings_when_the_rotating_log_works(app, monkeypatch):
    root = logging.getLogger("melos")
    saved = root.handlers[:]
    root.handlers.clear()
    try:
        server.setup_logging(app.config)
        streams = [h for h in root.handlers if type(h) is logging.StreamHandler]
        assert streams and streams[0].level == logging.WARNING
    finally:
        for handler in root.handlers:
            if handler not in saved:
                handler.close()
        root.handlers[:] = saved


def test_the_permanent_server_keeps_the_bundle_variables(tmp_path, monkeypatch):
    monkeypatch.setenv("MELOS_BUNDLE", "1")
    monkeypatch.setenv("MELOS_APP_PATH", "/Applications/Melos.app")
    plist = service.build_plist(python=tmp_path / "python3", server_dir=tmp_path, site_packages=tmp_path,
                                port=8642, data_dir=tmp_path / "d", music_dir=tmp_path / "m")
    env = plist["EnvironmentVariables"]
    assert env["MELOS_BUNDLE"] == "1" and env["MELOS_APP_PATH"] == "/Applications/Melos.app"


def test_a_lasting_task_failure_logs_its_trace_once_an_hour(app, monkeypatch, caplog):
    sched = scheduler.Scheduler(app)
    for name in [n for n in dir(sched) if n.startswith("_") and callable(getattr(sched, n))
                 and n in {"_mixes", "_discoveries", "_radar", "_retention", "_covers", "_loudness",
                           "_credits", "_album_merge", "_lyrics", "_auto_backup", "_ytdlp",
                           "_update_check", "_caches"}]:
        monkeypatch.setattr(sched, name, lambda: None)

    def boom():
        raise RuntimeError("base verrouillée")

    monkeypatch.setattr(sched, "_radar", boom)
    with caplog.at_level(logging.INFO, logger="melos.scheduler"):
        for _ in range(5):
            sched.tick()
    traces = [r for r in caplog.records if r.exc_info]
    assert len(traces) == 1
    assert sum("failed again" in r.getMessage() for r in caplog.records) == 4
