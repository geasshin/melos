"""Mises à jour : comparaison de versions, contrôle GitHub, téléchargement, script de remplacement."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from melos import db, scheduler, settings, updates


# ---------------------------------------------------------------- versions

@pytest.mark.parametrize("text,expected", [
    ("0.1.0", (0, 1, 0)), ("v0.2.0", (0, 2, 0)), ("0.2.0-beta.1", (0, 2, 0)),
    ("v1.0", (1, 0)), ("", ()), ("nonsense", ()), ("0.10.3", (0, 10, 3)),
])
def test_parse_version(text, expected):
    assert updates.parse_version(text) == expected


def _next_patch(text: str) -> str:
    """La version juste au-dessus, sans dépendre du numéro courant du projet."""
    head = text.lstrip("v").split("-")[0]
    parts = [int(p) for p in (head.split(".") + ["0", "0"])[:3]]
    return ".".join(str(p) for p in (parts[0], parts[1], parts[2] + 1))


def test_newer_version_wins():
    assert updates.parse_version("0.10.0") > updates.parse_version("0.9.9")
    current = updates.current_version()
    assert updates.parse_version(_next_patch(current)) > updates.parse_version(current)
    assert updates.parse_version(current) == updates.parse_version(current)


def test_state_relies_on_the_cache(app):
    (Path(app.config.data_dir) / "update.json").write_text(json.dumps({
        "latest": "v9.9.9", "url": "https://example", "notes": "n", "checked_at": "2026-01-01T00:00:00Z",
        "checked_at_ts": 1, "published_at": "2026-01-01T00:00:00Z"}))
    state = updates.state(app)
    assert state["current"] == updates.current_version()
    assert state["available"] is True and state["latest"] == "v9.9.9"
    assert state["bundled"] is False  # les tests ne tournent pas dans le bundle


def test_check_reads_a_release_once(app):
    app.config.network = True
    calls = []

    def fake_http(url, timeout=8, headers=None):
        calls.append(url)
        return 200, json.dumps({
            "tag_name": "v9.9.9", "html_url": "https://github.com/geasshin/melos/releases/tag/v9.9.9",
            "body": "### Nouveautés\n\n**Radar** plus rapide.\n", "published_at": "2026-12-06T10:00:00Z",
            "assets": [{"name": "Melos-9.9.9-macos.zip", "browser_download_url": "https://x/Melos-9.9.9-macos.zip"},
                       {"name": "Melos-9.9.9.dmg", "browser_download_url": "https://x/Melos-9.9.9.dmg"}]}).encode()

    original = updates._http
    updates._http = fake_http
    try:
        first = updates.check(app, force=True)
        assert first["available"] is True
        assert "Nouveautés" in first["notes"] and "**" not in first["notes"]
        second = updates.check(app)  # cache : pas de second appel
        assert len(calls) == 1
        assert second["available"] is True
    finally:
        updates._http = original


def test_check_records_a_github_failure(app):
    app.config.network = True

    def failing(url, timeout=8, headers=None):
        return 404, b"{}"
    original = updates._http
    updates._http = failing
    try:
        state = updates.check(app, force=True)
        assert state["available"] is False
        assert "Aucune release" in state["error"]
    finally:
        updates._http = original


def test_install_refuses_outside_the_bundle(app):
    with pytest.raises(updates.UpdateError, match="application macOS"):
        updates.install(app)


def test_install_needs_a_newer_version(app, monkeypatch):
    app.config.network = True
    monkeypatch.setenv("MELOS_BUNDLE", "1")
    monkeypatch.setenv("MELOS_APP_PATH", str(app.config.data_dir))
    with pytest.raises(updates.UpdateError, match="plus récente"):
        updates.install(app)


def test_expected_sum_reads_the_sums_file():
    text = "abc123  Melos-0.2.0.dmg\nDEF456  *Melos-0.2.0-macos.zip\n"
    assert updates._expected_sum(text, "Melos-0.2.0-macos.zip") == "def456"
    assert updates._expected_sum(text, "absent.zip") is None


# ---------------------------------------------------------------- installation réelle

def _fake_bundle(root: Path, marker: str) -> Path:
    bundle = root / "Melos.app" / "Contents" / "MacOS"
    bundle.mkdir(parents=True)
    (bundle / "Melos").write_text(marker)
    return root / "Melos.app"


def test_download_checks_the_sum_and_unpacks(tmp_path, monkeypatch):
    """La chaîne de téléchargement s’arrête proprement sur une somme fausse, et accepte la bonne."""
    app_zip = tmp_path / "Melos-9.9.9-macos.zip"
    payload = tmp_path / "payload"
    _fake_bundle(payload, "nouvelle version")
    with zipfile.ZipFile(app_zip, "w") as archive:
        archive.write(payload / "Melos.app/Contents/MacOS/Melos", "Melos.app/Contents/MacOS/Melos")
    digest = hashlib.sha256(app_zip.read_bytes()).hexdigest()

    class App:
        pass

    fake_app = App()
    fake_app.config = type("C", (), {"data_dir": tmp_path, "network": True, "cache_dir": tmp_path / "cache"})()
    (tmp_path / "cache").mkdir()
    (tmp_path / "update.json").write_text(json.dumps({"latest": "v9.9.9", "zip_url": "https://x/z.zip",
                                                      "zip_name": "Melos-9.9.9-macos.zip"}))
    (tmp_path / "Melos.app/Contents/MacOS").mkdir(parents=True)
    (tmp_path / "Melos.app/Contents/MacOS/Melos").write_text("ancienne version")

    class Jobs:
        def __init__(self): self.jobs = {}
        def get(self, name): return self.jobs.get(name)
        def set(self, name, state): self.jobs[name] = dict(state)
        def update(self, name, **fields): self.jobs.setdefault(name, {}).update(fields)
        def running(self, name): return (self.jobs.get(name) or {}).get("status") == "running"

    fake_app.jobs = Jobs()
    monkeypatch.setenv("MELOS_BUNDLE", "1")
    monkeypatch.setenv("MELOS_APP_PATH", str(tmp_path / "Melos.app"))
    monkeypatch.setattr(updates.os, "getppid", lambda: 999999)

    launched = {}

    class FakePopen:
        def __init__(self, args, **kwargs):
            launched["args"] = args

    monkeypatch.setattr(updates.subprocess, "Popen", FakePopen)

    def fake_run(args, **kwargs):
        # ditto décompresse pour de vrai (le zip est un vrai zip), codesign et osascript sont neutres.
        if isinstance(args, list) and args and args[0].endswith("ditto"):
            with zipfile.ZipFile(args[-2]) as archive:
                archive.extractall(args[-1])
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(updates.subprocess, "run", fake_run)

    def fake_http(url, timeout=8, headers=None):
        if url.endswith("SHA256SUMS"):
            return 200, f"{digest}  Melos-9.9.9-macos.zip\n".encode()
        return 200, b""

    original_http = updates._http
    updates._http = fake_http

    def fake_download(url, target, label, on_progress):
        shutil.copy(app_zip, target)

    monkeypatch.setattr(updates, "_download", fake_download)
    try:
        updates._run_install(fake_app)
    finally:
        updates._http = original_http

    assert fake_app.jobs.get("update")["status"] == "done", fake_app.jobs.get("update")
    assert launched["args"][0] == "/bin/sh"
    assert launched["args"][1].endswith("install.sh")
    script = Path(launched["args"][1])
    assert script.exists() and os.access(script, os.X_OK)
    assert (script.parent / "unpacked" / "Melos.app" / "Contents" / "MacOS" / "Melos").read_text() == "nouvelle version"


def test_the_swap_replaces_the_bundle_and_relaunches(tmp_path):
    """Le script remplace l’app (même avec des dossiers en lecture seule dedans) et relance."""
    app = _signed_bundle(tmp_path / "Applications", "ancienne")
    # Comme le bundle livré : des fichiers dans des dossiers en lecture seule (sceau de signature).
    inner = app / "Contents" / "Resources" / "server"
    inner.mkdir(parents=True)
    (inner / "__init__.py").write_text("x")
    (app / "Contents" / "Resources" / "server").chmod(0o555)
    (app / "Contents" / "Resources").chmod(0o555)
    new_app = _signed_bundle(tmp_path / "new", "nouvelle")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    opened = tmp_path / "opened.txt"
    (bindir / "open").write_text(f'#!/bin/sh\necho "$1" >> "{opened}"\n')
    (bindir / "open").chmod(0o755)
    script = tmp_path / "install.sh"
    script.write_text(updates.SWAP_SCRIPT)
    log = tmp_path / "install.log"
    env = {**os.environ, "PATH": f"{bindir}:/usr/bin:/bin"}

    done = subprocess.run(["/bin/sh", str(script), str(app), str(new_app), "999999", str(log)],
                          env=env, capture_output=True, text=True, timeout=120)

    assert done.returncode == 0, log.read_text()
    assert _marque(app) == "nouvelle"
    assert not (tmp_path / "Applications" / "Melos.app.ancienne").exists()
    assert not (tmp_path / "Applications" / "Melos-nouveau.app").exists()
    assert opened.read_text().strip() == str(app)


def test_a_swap_that_cannot_place_the_new_bundle_keeps_the_old_one(tmp_path):
    """Dossier non modifiable : l’ancienne application reste en place, et le message le dit."""
    root = tmp_path / "verrou"
    root.mkdir()
    app = _signed_bundle(root, "ancienne")
    new_app = _signed_bundle(tmp_path / "new", "nouvelle")
    script = tmp_path / "install.sh"
    script.write_text(updates.SWAP_SCRIPT)
    log = tmp_path / "install.log"
    root.chmod(0o555)
    try:
        done = subprocess.run(["/bin/sh", str(script), str(app), str(new_app), "999999", str(log)],
                              capture_output=True, text=True, timeout=120)
    finally:
        root.chmod(0o755)

    assert done.returncode != 0
    assert _marque(app) == "ancienne"
    assert "n’a pas été modifiée" in (tmp_path / "install.log.message").read_text()


# ---------------------------------------------------------------- routes

def test_update_route_shape(client):
    status, body = client.get("/api/update")
    assert status == 200
    assert set(body) >= {"current", "available", "bundled", "repo", "job"}
    assert body["current"] == updates.current_version()
    assert body["repo"] == "geasshin/melos"


def _stale_cache(app, minutes: float) -> tuple[Path, float]:
    """Écrit un cache de mise à jour vieux de `minutes` ; rend le fichier et son horodatage."""
    path = Path(app.config.data_dir) / "update.json"
    old = time.time() - minutes * 60
    path.write_text(json.dumps({"latest": "v9.9.9", "checked_at": "2026-12-06T10:00:00Z",
                                "checked_at_ts": old}), encoding="utf-8")
    return path, old


def test_get_update_starts_a_stale_check_without_waiting(app, client, monkeypatch):
    """Cache de 45 minutes : la route répond tout de suite, et le contrôle part en tâche de fond.

    Le faux réseau dort une seconde : si le contrôle tournait dans le fil de la requête, la
    réponse mettrait plus d'une demi-seconde. La preuve du déclenchement est la date du cache,
    réécrite par le contrôle (en échec hors réseau, ce qui est permis ici).
    """
    app.config.network = True
    state_file, old = _stale_cache(app, 45)

    started = threading.Event()

    def slow_offline(url, timeout=8, headers=None):
        started.set()
        time.sleep(1.0)
        raise updates.UpdateError("GitHub ne répond pas. Vérifie la connexion et réessaie.")

    monkeypatch.setattr(updates, "_http", slow_offline)

    began = time.monotonic()
    status, body = client.get("/api/update")
    elapsed = time.monotonic() - began

    assert status == 200 and body["available"] is True
    assert elapsed < 0.7, f"la route a attendu le contrôle ({elapsed:.2f} s)"
    assert started.wait(2.0), "aucun contrôle de fond n'a démarré"

    deadline = time.monotonic() + 3.0
    fresh = {}
    while time.monotonic() < deadline:
        try:
            fresh = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            fresh = {}
        if float(fresh.get("checked_at_ts") or 0) > old:
            break
        time.sleep(0.02)
    assert float(fresh.get("checked_at_ts") or 0) > old, "le contrôle de fond n'a pas réécrit le cache"
    assert "GitHub" in (fresh.get("error") or "")


def test_get_update_leaves_a_fresh_cache_alone(app, client, monkeypatch):
    """Cache de moins de trente minutes : aucun contrôle ne part (la règle des 30 minutes)."""
    app.config.network = True
    path = Path(app.config.data_dir) / "update.json"
    path.write_text(json.dumps({"latest": "v9.9.9", "checked_at_ts": time.time()}), encoding="utf-8")
    calls = []
    monkeypatch.setattr(updates, "_http", lambda *a, **k: calls.append(a))

    status, _ = client.get("/api/update")
    time.sleep(0.4)

    assert status == 200
    assert calls == [], "un cache frais ne doit pas déclencher de contrôle"


def test_get_update_does_not_stack_on_a_running_check(app, client, monkeypatch):
    """Un contrôle déjà en cours (planificateur, POST /check) : la route n'en lance pas un second."""
    app.config.network = True
    _stale_cache(app, 45)
    calls = []
    monkeypatch.setattr(updates, "_http", lambda *a, **k: calls.append(a))

    assert updates.LOCK.acquire(timeout=1)
    try:
        status, _ = client.get("/api/update")
        time.sleep(0.3)
        assert status == 200
        assert calls == [], "aucun second contrôle ne doit partir"
        assert updates._refresh_lock.locked() is False, "aucun fil de rafraîchissement ne doit tourner"
    finally:
        updates.LOCK.release()


def test_install_route_refuses_outside_the_bundle(client):
    status, body = client.post("/api/update/install", {})
    assert status == 422
    assert body["error"]["code"] == "update_refused"


# ---------------------------------------------------------------- contrôle quotidien

# Heure locale fixe, après le créneau de 11 h : les tests ne dépendent pas de l'horloge.
CHECK_TIME = datetime(2026, 12, 6, 11, 5)


def _fake_check(calls, *, error=None, available=True):
    def fake(app, force=False):
        calls.append(force)
        return {"current": "0.1.0", "latest": "v9.9.9" if available else None,
                "available": available and error is None, "error": error}
    return fake


def _stamps(app) -> tuple:
    with app.db() as conn:
        return (db.get_setting(conn, scheduler.UPDATE_CHECK_SETTING),
                db.get_setting(conn, scheduler.UPDATE_OK_SETTING))


def test_check_due_repeats_every_four_hours(app, monkeypatch):
    """Vrai au premier passage, faux pendant quatre heures, vrai à la quatrième heure du même jour."""
    app.config.network = True
    calls = []
    monkeypatch.setattr(updates, "check", _fake_check(calls))
    monkeypatch.setattr(updates, "install", lambda app: pytest.fail("aucune installation automatique"))

    assert scheduler.check_due(app, now=CHECK_TIME) is True
    assert scheduler.run_update_check(app, now=CHECK_TIME) is True
    assert calls == [True]  # contrôle forcé : le cache de six heures ne décide pas
    assert app.jobs.get("update") is None  # un téléchargement ne démarre jamais seul

    assert scheduler.check_due(app, now=CHECK_TIME) is False
    assert scheduler.check_due(app, now=CHECK_TIME + timedelta(hours=1)) is False
    assert scheduler.check_due(app, now=CHECK_TIME + timedelta(hours=3, minutes=59)) is False
    # Quatre heures plus tard, le même jour : le second contrôle est permis.
    assert scheduler.check_due(app, now=CHECK_TIME + timedelta(hours=4)) is True
    assert scheduler.run_update_check(app, now=CHECK_TIME + timedelta(hours=4)) is True
    assert calls == [True, True]
    # Le lendemain tôt, la garde de 11 h tient toujours.
    assert scheduler.check_due(app, now=datetime(2026, 12, 7, 7, 5)) is False
    assert scheduler.check_due(app, now=datetime(2026, 12, 7, 11, 5)) is True

    assert scheduler.run_update_check(app, now=CHECK_TIME) is False
    assert len(calls) == 2


def test_two_checks_in_the_same_hour_are_refused(app, monkeypatch):
    """Même créneau : 11 h 05 puis 11 h 35 ne donne pas deux contrôles, la garde des 4 h décide."""
    app.config.network = True
    calls = []
    monkeypatch.setattr(updates, "check", _fake_check(calls))

    assert scheduler.run_update_check(app, now=CHECK_TIME) is True
    assert scheduler.check_due(app, now=CHECK_TIME + timedelta(minutes=30)) is False
    assert scheduler.run_update_check(app, now=CHECK_TIME + timedelta(minutes=30)) is False
    assert len(calls) == 1


def test_first_check_does_not_wait_for_eleven(app, monkeypatch):
    """Une bibliothèque neuve sait tout de suite qu'une version existe."""
    app.config.network = True
    monkeypatch.setattr(updates, "check", _fake_check([]))
    assert scheduler.check_due(app, now=datetime(2026, 12, 6, 8, 0)) is True


def test_check_due_needs_the_network(app):
    app.config.network = False
    assert scheduler.check_due(app, now=CHECK_TIME) is False


def test_scheduler_tick_includes_the_version_check(app, monkeypatch):
    """La tâche est branchée dans le tick des tâches quotidiennes."""
    calls = []
    monkeypatch.setattr(scheduler, "run_update_check", lambda app, now=None: calls.append(app) or True)
    scheduler.Scheduler(app, first_delay=0).tick()
    assert calls == [app]


def test_auto_update_check_defaults_on_and_stops_the_task(app, monkeypatch):
    app.config.network = True
    calls = []
    monkeypatch.setattr(updates, "check", _fake_check(calls))

    assert settings.get_settings(app)["auto_update_check"] is True
    assert scheduler.check_due(app, now=CHECK_TIME) is True

    state = settings.update_settings(app, {"auto_update_check": False})
    assert state["auto_update_check"] is False
    assert settings.get_settings(app)["auto_update_check"] is False
    assert scheduler.check_due(app, now=CHECK_TIME) is False
    assert scheduler.run_update_check(app, now=CHECK_TIME) is False
    assert calls == []
    assert _stamps(app) == (None, None)

    assert settings.update_settings(app, {"auto_update_check": True})["auto_update_check"] is True
    assert scheduler.check_due(app, now=CHECK_TIME) is True


def test_auto_update_check_route(app, client):
    assert client.get("/api/settings")[1]["auto_update_check"] is True
    status, body = client.patch("/api/settings", {"auto_update_check": False})
    assert status == 200 and body["auto_update_check"] is False
    assert client.get("/api/settings")[1]["auto_update_check"] is False


def test_last_check_survives_a_restart(app, monkeypatch):
    """Le dernier contrôle vit en base : un redémarrage ne relance pas la vérification."""
    app.config.network = True
    monkeypatch.setattr(updates, "check", _fake_check([]))
    assert scheduler.run_update_check(app, now=CHECK_TIME) is True
    assert _stamps(app)[1] is not None

    from melos.config import Config
    from melos.server import MelosApp
    restarted = MelosApp(Config(data_dir=app.config.data_dir, music_dir=app.config.music_dir,
                                static_dir=app.config.static_dir, background=False,
                                network=True, port=0))
    assert scheduler.check_due(restarted, now=CHECK_TIME + timedelta(minutes=30)) is False
    assert scheduler.check_due(restarted, now=datetime(2026, 12, 7, 11, 5)) is True


def test_failed_check_is_an_attempt_not_a_success(app, monkeypatch):
    """Réseau coupé : la journée n'est pas réessayée, et rien ne passe pour un succès."""
    app.config.network = True

    def offline(*args, **kwargs):
        raise updates.UpdateError("GitHub ne répond pas. Vérifie la connexion et réessaie.")

    monkeypatch.setattr(updates, "check", offline)
    assert scheduler.run_update_check(app, now=CHECK_TIME) is True

    attempt, success = _stamps(app)
    assert attempt is not None and success is None
    assert updates.state(app)["checked_at"] is None  # aucun état de contrôle écrit
    assert scheduler.check_due(app, now=CHECK_TIME + timedelta(minutes=5)) is False
    assert scheduler.run_update_check(app, now=CHECK_TIME + timedelta(minutes=5)) is False


def test_network_error_writes_no_latest_version(app, monkeypatch):
    """Le vrai `check` en échec garde une erreur, jamais une version ni un succès."""
    app.config.network = True

    def unreachable(url, timeout=8, headers=None):
        raise updates.UpdateError("GitHub ne répond pas. Vérifie la connexion et réessaie.")

    monkeypatch.setattr(updates, "_http", unreachable)
    assert scheduler.run_update_check(app, now=CHECK_TIME) is True

    status = updates.state(app)
    assert status["available"] is False and status["latest"] is None
    assert status["error"] and "GitHub" in status["error"]
    assert _stamps(app)[1] is None

# ---------------------------------------------------------------- le cache des mises à jour

def test_an_abandoned_update_folder_leaves_and_a_fresh_one_stays(app):
    """Un dossier laissé par un échec ou un arrêt ne sert plus ; celui d'une mise à jour en cours reste."""
    cache = Path(app.config.cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    old = cache / "melos-update-abandonne"
    old.mkdir()
    (old / "Melos.app").mkdir()
    stamp = time.time() - 7200
    os.utime(old, (stamp, stamp))
    fresh = cache / "melos-update-en-cours"
    fresh.mkdir()

    updates.cleanup_workdirs(app)

    assert not old.exists()
    assert fresh.exists()


def test_the_server_sweeps_the_cache_when_it_starts(app, monkeypatch):
    """Le serveur appelle le nettoyage au démarrage : sans cet appel, le cache grossit sans fin."""
    from melos import server

    called = []
    monkeypatch.setattr(updates, "cleanup_workdirs", lambda a: called.append(a))
    monkeypatch.setattr(server, "DownloadWorker", None, raising=False)
    monkeypatch.setattr(server, "Scheduler", None, raising=False)

    class Stop:
        def start(self):
            pass

    monkeypatch.setitem(sys.modules, "melos.downloader",
                        type("m", (), {"DownloadWorker": lambda a: Stop()}))
    monkeypatch.setitem(sys.modules, "melos.scheduler", type("m", (), {"Scheduler": lambda a: Stop()}))
    monkeypatch.setattr(server, "_watch_bundle_version", lambda stop: None)

    app.config = type(app.config)(**{**app.config.__dict__, "background": True})
    app.start_background()
    for _ in range(50):
        if called:
            break
        time.sleep(0.02)

    assert called == [app]

# ---------------------------------------------------------------- le remplacement du bundle

def _signed_bundle(root: Path, marque: str) -> Path:
    """Un paquet signé ad hoc qui survit à une copie `ditto` : l’exécutable est un vrai binaire.

    Le marqueur est un fichier de `Contents` écrit AVANT la signature : ajouté après, il ferait
    échouer `codesign --verify` (« not signed at all »). Un exécutable en script shell ne suffit
    pas non plus : `ditto` perd alors la signature, ce que le vrai Melos.app ne fait pas (vérifié).
    """
    app = root / "Melos.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    shutil.copy("/bin/echo", app / "Contents" / "MacOS" / "Melos")
    # Un Info.plist complet : sans CFBundleExecutable ni CFBundlePackageType, une copie sous un
    # autre nom que Melos.app perd sa signature aux yeux de codesign.
    (app / "Contents" / "Info.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict>'
        '<key>CFBundleExecutable</key><string>Melos</string>'
        '<key>CFBundleIdentifier</key><string>fr.aurelientrouble.melos.test</string>'
        '<key>CFBundlePackageType</key><string>APPL</string>'
        f'<key>CFBundleShortVersionString</key><string>{marque}</string>'
        '</dict></plist>')
    done = subprocess.run(["/usr/bin/codesign", "--force", "-s", "-", str(app)],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return app


def _marque(app: Path) -> str:
    """Le marqueur du paquet : la version inscrite dans son Info.plist."""
    info = (app / "Contents" / "Info.plist").read_text()
    return info.split("<key>CFBundleShortVersionString</key><string>")[1].split("</string>")[0]


def _run_swap(tmp_path: Path, app: Path, new: Path):
    """Exécute le vrai script du produit, avec un `open` factice : rien ne doit se lancer en test."""
    shim = tmp_path / "bin"
    shim.mkdir()
    opened = shim / "open"
    opened.write_text("#!/bin/sh\necho \"$1\" >> \"" + str(tmp_path / "open.log") + "\"\n")
    opened.chmod(0o755)
    script = tmp_path / "install.sh"
    script.write_text(updates.SWAP_SCRIPT)
    log = tmp_path / "install.log"
    env = {**os.environ, "PATH": str(shim) + ":" + os.environ.get("PATH", "")}
    done = subprocess.run(["/bin/sh", str(script), str(app), str(new), "999999", str(log)],
                          capture_output=True, text=True, env=env)
    return done, log


def test_the_new_bundle_replaces_the_old_one(tmp_path):
    app = _signed_bundle(tmp_path / "apps", "ancienne")
    new = _signed_bundle(tmp_path / "neuf", "nouvelle")

    done, log = _run_swap(tmp_path, app, new)

    assert done.returncode == 0, log.read_text()
    assert _marque(app) == "nouvelle"
    assert not (tmp_path / "apps" / "Melos-nouveau.app").exists()
    assert not (tmp_path / "apps" / "Melos.app.ancienne").exists()
    assert (tmp_path / "open.log").read_text().strip() == str(app)


def test_a_failed_copy_leaves_the_app_untouched(tmp_path):
    """Le défaut du 7 décembre : l’application avait été retirée avant que la copie réussisse."""
    app = _signed_bundle(tmp_path / "apps", "ancienne")

    done, log = _run_swap(tmp_path, app, tmp_path / "absent" / "Melos.app")

    assert done.returncode != 0
    assert _marque(app) == "ancienne", "l’application en place doit rester intacte"
    assert not (tmp_path / "open.log").exists(), "rien ne se lance quand rien n’a été posé"
    assert "n’a pas été modifiée" in (tmp_path / "install.log.message").read_text()


def test_a_bundle_that_cannot_be_verified_leaves_the_app_untouched(tmp_path):
    app = _signed_bundle(tmp_path / "apps", "ancienne")
    faux = tmp_path / "faux" / "Melos.app"
    (faux / "Contents" / "MacOS").mkdir(parents=True)
    exe = faux / "Contents" / "MacOS" / "Melos"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)

    done, _ = _run_swap(tmp_path, app, faux)

    assert done.returncode != 0
    assert _marque(app) == "ancienne"
