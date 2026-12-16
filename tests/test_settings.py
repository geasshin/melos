"""Settings: music folder, disk usage, yt-dlp wheel update, restart, addresses. No network."""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
import zipfile
from collections import namedtuple

import pytest

from melos import db, settings
from melos.http import HttpError

from conftest import add_track

IFCONFIG = (
    "lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384\n"
    "\tinet 127.0.0.1 netmask 0xff000000\n"
    "gif0: flags=8010<POINTOPOINT,MULTICAST> mtu 1280\n"
    "en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500\n"
    "\tether 3c:22:fb:00:00:01\n"
    "\tinet 192.168.1.42 netmask 0xffffff00 broadcast 192.168.1.255\n"
    "\tstatus: active\n"
    "en5: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500\n"
    "\tinet 169.254.12.34 netmask 0xffff0000 broadcast 169.254.255.255\n"
    "utun3: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1380\n"
    "\tinet 100.101.102.103 --> 100.101.102.103 netmask 0xffffffff\n"
    "en7: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500\n"
    "\tinet 10.0.0.9 netmask 0xffffff00 broadcast 10.0.0.255\n"
)


def _error(call, status: int, code: str) -> HttpError:
    with pytest.raises(HttpError) as caught:
        call()
    assert caught.value.status == status
    assert caught.value.code == code
    return caught.value


def _wait_job(app, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = app.jobs.get("ytdlp")
        if job and job.get("status") != "running":
            return job
        time.sleep(0.01)
    raise AssertionError(f"yt-dlp job still running: {app.jobs.get('ytdlp')}")


# ---------------------------------------------------------------- read

def test_get_settings_shape(app):
    state = settings.get_settings(app)
    assert state["version"] == app.version
    assert state["music_dir"] == str(app.music_dir())
    assert state["data_dir"] == str(app.config.data_dir)
    assert state["radar_days"] == 30
    assert set(state["disk"]) == {"library_bytes", "managed_bytes", "track_count", "free_bytes",
                                  "total_bytes", "low_space"}
    assert set(state["ytdlp"]) == {"version", "installed", "restart_required", "job", "last_update_at"}
    assert state["ytdlp"]["job"] is None and state["ytdlp"]["last_update_at"] is None
    assert set(state["tools"]) == {"ffmpeg", "avconvert", "js_runtime"}
    assert state["spotify"] == {"configured": False, "client_id": None}
    assert state["addresses"][0] == {"label": "Ce Mac", "url": f"http://127.0.0.1:{app.config.port}",
                                     "secure": False, "note": "Sur ce Mac seulement."}


def test_disk_usage_counts_library_and_managed(app, tmp_path):
    plain = tmp_path / "plain.m4a"
    managed = tmp_path / "managed.m4a"
    plain.write_bytes(b"a" * 100)
    managed.write_bytes(b"b" * 40)
    add_track(app, plain, "Simple", "Artiste")
    add_track(app, managed, "Géré", "Artiste", managed=1)
    usage = settings.disk_usage(app)
    assert usage["track_count"] == 2
    assert usage["library_bytes"] == 140
    assert usage["managed_bytes"] == 40
    assert usage["free_bytes"] > 0 and usage["total_bytes"] > 0


@pytest.mark.parametrize(("free_bytes", "expected"), [
    (5_000_000_000, False),   # pile 5 Go : « descendre sous » est strict
    (4_900_000_000, True),
    (5_100_000_000, False),
    (0, True),
])
def test_low_disk_warning_decides_on_injected_bytes(free_bytes, expected):
    assert settings.low_disk_warning(free_bytes) is expected


def test_disk_usage_reports_low_space_from_injected_free_bytes(app, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(settings.shutil, "disk_usage",
                        lambda path: usage(total=100_000_000_000, used=96_000_000_000,
                                           free=4_000_000_000))
    disk = settings.disk_usage(app)
    assert disk["free_bytes"] == 4_000_000_000
    assert disk["low_space"] is True


# ---------------------------------------------------------------- update

def test_update_music_dir_creates_and_persists(app, tmp_path):
    before = app.music_dir()
    track_file = before / "reste.m4a"
    track_file.write_bytes(b"x")
    track_id = add_track(app, track_file, "Reste", "Artiste")

    target = tmp_path / "nouvelle" / "musique"
    state = settings.update_settings(app, {"music_dir": str(target)})
    assert target.is_dir()
    assert state["music_dir"] == str(target.resolve())
    assert app.music_dir() == target.resolve()
    with app.db() as conn:
        row = conn.execute("SELECT path FROM tracks WHERE id = ?", (track_id,)).fetchone()
    assert row["path"] == str(track_file) and track_file.exists()


def test_update_music_dir_rejects_a_file(app, tmp_path):
    before = app.music_dir()
    not_a_dir = tmp_path / "fichier.txt"
    not_a_dir.write_text("x")
    err = _error(lambda: settings.update_settings(app, {"music_dir": str(not_a_dir)}),
                 422, "music_dir_invalid")
    assert "dossier musique" in err.message
    assert app.music_dir() == before


def test_update_music_dir_rejects_relative_path(app):
    err = _error(lambda: settings.update_settings(app, {"music_dir": "relative/musique"}),
                 422, "music_dir_invalid")
    assert "absolu" in err.message


def test_update_music_dir_rejects_unwritable(app, tmp_path):
    locked = tmp_path / "verrouille"
    locked.mkdir()
    os.chmod(locked, 0o500)
    try:
        if os.access(locked, os.W_OK):
            pytest.skip("running as root: permissions are not enforced")
        _error(lambda: settings.update_settings(app, {"music_dir": str(locked)}),
               422, "music_dir_invalid")
    finally:
        os.chmod(locked, 0o700)


def test_update_validates_before_touching_disk(app, tmp_path):
    target = tmp_path / "ne-doit-pas-naitre"
    _error(lambda: settings.update_settings(app, {"music_dir": str(target), "radar_days": 3}),
           422, "radar_days_invalid")
    assert not target.exists()


def test_radar_days_bounds(app):
    assert settings.update_settings(app, {"radar_days": 7})["radar_days"] == 7
    assert settings.update_settings(app, {"radar_days": 365})["radar_days"] == 365
    assert settings.update_settings(app, {"radar_days": "45"})["radar_days"] == 45
    for bad in (6, 0, 366, "beaucoup", True):
        _error(lambda value=bad: settings.update_settings(app, {"radar_days": value}),
               422, "radar_days_invalid")


def test_secret_is_never_returned(app, client):
    state = settings.update_settings(app, {"spotify_client_id": "mon-id",
                                           "spotify_client_secret": "mon-secret"})
    assert state["spotify"] == {"configured": True, "client_id": "mon-id"}
    status, body = client.get("/api/settings")
    assert status == 200
    assert body["spotify"] == {"configured": True, "client_id": "mon-id"}
    assert "mon-secret" not in json.dumps(body)
    assert "client_secret" not in json.dumps(body["spotify"])


def test_secret_can_be_cleared(app):
    settings.update_settings(app, {"spotify_client_id": "mon-id", "spotify_client_secret": "s"})
    state = settings.update_settings(app, {"spotify_client_secret": ""})
    assert state["spotify"]["configured"] is False
    assert state["spotify"]["client_id"] == "mon-id"


def test_spotify_credentials_must_be_text(app):
    _error(lambda: settings.update_settings(app, {"spotify_client_secret": 42}),
           422, "spotify_invalid")


def test_installed_version_reads_pylib(app):
    assert settings.installed_ytdlp_version(app) is None
    package = app.config.pylib_dir / "yt_dlp"
    package.mkdir(parents=True)
    (package / "version.py").write_text('__version__ = "2025.1.1"\n', encoding="utf-8")
    assert settings.installed_ytdlp_version(app) == "2025.1.1"
    dist = app.config.pylib_dir / "yt_dlp-2026.2.2.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: yt-dlp\nVersion: 2026.2.2\n\n",
                                   encoding="utf-8")
    assert settings.installed_ytdlp_version(app) == "2026.2.2"


# ---------------------------------------------------------------- yt-dlp wheels

def _make_wheel(version: str, package: str = "yt-dlp") -> bytes:
    prefix = "yt_dlp" if package == "yt-dlp" else "yt_dlp_ejs"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        if prefix == "yt_dlp":
            archive.writestr("yt_dlp/__init__.py", "")
            archive.writestr("yt_dlp/version.py", f'__version__ = "{version}"\n')
        else:
            archive.writestr("yt_dlp_ejs/__init__.py", "")
        archive.writestr(f"{prefix}-{version}.dist-info/METADATA",
                         f"Metadata-Version: 2.1\nName: {package}\nVersion: {version}\n\n")
        archive.writestr(f"{prefix}-{version}.dist-info/RECORD", "")
    return buffer.getvalue()


def _wheel_url(package: str, version: str) -> str:
    return f"https://files.example.invalid/{package.replace('-', '_')}-{version}-py3-none-any.whl"


def _pypi_payload(package: str, version: str, wheel: bytes, digest: str | None = None) -> bytes:
    return json.dumps({
        "info": {"version": version},
        "urls": [{
            "packagetype": "bdist_wheel",
            "url": _wheel_url(package, version),
            "filename": _wheel_url(package, version).rsplit("/", 1)[-1],
            "digests": {"sha256": digest or hashlib.sha256(wheel).hexdigest()},
        }],
    }).encode()


def _serve(releases: dict[str, tuple[str, bytes]], override: dict[str, str] | None = None):
    """Fake settings._http for PyPI JSON and wheel downloads. Records the URLs it served."""
    served: list[str] = []
    payloads = {f"{settings.PYPI_BASE}/{package}/json": _pypi_payload(package, version, wheel,
                                                                      (override or {}).get(package))
                for package, (version, wheel) in releases.items()}
    wheels = {_wheel_url(package, version): wheel for package, (version, wheel) in releases.items()}

    def fake(method, url, headers=None, data=None, timeout=20):
        served.append(url)
        if url in payloads:
            return 200, {}, payloads[url]
        if url in wheels:
            return 200, {}, wheels[url]
        raise AssertionError(f"unexpected request: {method} {url}")

    return fake, served


def _seed_pylib(app, version: str = "2020.1.1") -> None:
    package = app.config.pylib_dir / "yt_dlp"
    package.mkdir(parents=True)
    (package / "version.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    dist = app.config.pylib_dir / f"yt_dlp-{version}.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text(f"Metadata-Version: 2.1\nName: yt-dlp\nVersion: {version}\n\n",
                                   encoding="utf-8")


def test_ytdlp_update_installs_wheels(app, monkeypatch):
    _seed_pylib(app)
    ytdlp_wheel = _make_wheel("2027.1.1")
    ejs_wheel = _make_wheel("1.0.0", "yt-dlp-ejs")
    fake, served = _serve({"yt-dlp": ("2027.1.1", ytdlp_wheel),
                           "yt-dlp-ejs": ("1.0.0", ejs_wheel)})
    monkeypatch.setattr(settings, "_http", fake)
    monkeypatch.setattr(settings, "ytdlp_version", lambda: "2026.12.6")

    started = settings.start_ytdlp_update(app)
    assert started["status"] in ("running", "done")
    job = _wait_job(app)
    assert job["status"] == "done"
    assert job["from_version"] == "2020.1.1" and job["to_version"] == "2027.1.1"
    assert job["message"] == "Relance Melos pour utiliser yt-dlp 2027.1.1."
    assert job["finished_at"]

    pylib = app.config.pylib_dir
    assert settings.installed_ytdlp_version(app) == "2027.1.1"
    assert '"2027.1.1"' in (pylib / "yt_dlp" / "version.py").read_text(encoding="utf-8")
    assert not (pylib / "yt_dlp-2020.1.1.dist-info").exists()
    assert (pylib / "yt_dlp-2027.1.1.dist-info" / "METADATA").exists()
    assert (pylib / "yt_dlp_ejs" / "__init__.py").exists()

    state = settings.get_settings(app)
    assert state["ytdlp"]["restart_required"] is True
    assert state["ytdlp"]["installed"] == "2027.1.1" and state["ytdlp"]["version"] == "2026.12.6"
    assert state["ytdlp"]["job"]["status"] == "done" and state["ytdlp"]["last_update_at"]
    assert any("pypi.org" in url for url in served)


def test_ytdlp_update_refuses_a_bad_sha(app, monkeypatch):
    _seed_pylib(app)
    wheel = _make_wheel("2027.1.1")
    fake, served = _serve({"yt-dlp": ("2027.1.1", wheel)}, override={"yt-dlp": "0" * 64})
    monkeypatch.setattr(settings, "_http", fake)
    monkeypatch.setattr(settings, "ytdlp_version", lambda: "2026.12.6")
    settings.start_ytdlp_update(app)
    job = _wait_job(app)
    assert job["status"] == "error" and "SHA-256" in job["message"]
    assert settings.installed_ytdlp_version(app) == "2020.1.1"
    assert '"2020.1.1"' in (app.config.pylib_dir / "yt_dlp" / "version.py").read_text()
    assert not (app.config.pylib_dir / "yt_dlp_ejs").exists()


def test_ytdlp_update_already_current(app, monkeypatch):
    wheel = _make_wheel("2026.12.6")
    ejs_wheel = _make_wheel("1.0.0", "yt-dlp-ejs")
    fake, served = _serve({"yt-dlp": ("2026.12.6", wheel),
                           "yt-dlp-ejs": ("1.0.0", ejs_wheel)})
    monkeypatch.setattr(settings, "_http", fake)
    monkeypatch.setattr(settings, "ytdlp_version", lambda: "2026.12.6")
    settings.start_ytdlp_update(app)
    job = _wait_job(app)
    assert job["status"] == "done"
    assert job["message"] == "yt-dlp est à jour (2026.12.6)."
    assert _wheel_url("yt-dlp", "2026.12.6") not in served
    assert (app.config.pylib_dir / "yt_dlp_ejs" / "__init__.py").exists()
    assert settings.get_settings(app)["ytdlp"]["restart_required"] is False


def test_ytdlp_same_release_in_two_spellings_is_already_current(app, monkeypatch):
    """Le cas mesuré : PyPI écrit « 2026.12.6 », le paquet déjà posé s'appelle « 2026.12.06 ».

    Comparées comme des chaînes, ces deux écritures passaient pour deux versions : « Mettre à jour »
    retéléchargeait 3 Mo et réécrivait pylib, puis le message du travail réclamait une relance pour
    une release que le serveur exécutait déjà.
    """
    _seed_pylib(app, "2026.12.06")
    wheel = _make_wheel("2026.12.06")
    ejs_wheel = _make_wheel("1.0.0", "yt-dlp-ejs")
    fake, served = _serve({"yt-dlp": ("2026.12.6", wheel),
                           "yt-dlp-ejs": ("1.0.0", ejs_wheel)})
    monkeypatch.setattr(settings, "_http", fake)
    monkeypatch.setattr(settings, "ytdlp_version", lambda: "2026.12.06")

    settings.start_ytdlp_update(app)
    job = _wait_job(app)

    assert job["status"] == "done"
    assert job["message"] == "yt-dlp est à jour (2026.12.06)."
    assert _wheel_url("yt-dlp", "2026.12.6") not in served
    assert settings.installed_ytdlp_version(app) == "2026.12.06"
    assert settings.get_settings(app)["ytdlp"]["restart_required"] is False


def test_restart_required_compares_releases_not_strings():
    """« 2026.12.6 » et « 2026.12.06 » sont la même release : pas de relance pour un zéro."""
    assert settings._restart_required("2026.12.6", "2026.12.06") is False
    assert settings._restart_required("2027.1.1", "2026.12.06") is True
    assert settings._restart_required(None, "2026.12.06") is False
    assert settings._restart_required("nightly", "nightly") is False
    assert settings._restart_required("nightly", "2026.12.06") is True


def test_auto_update_is_silent_and_never_raises(app, monkeypatch):
    app.config.network = False
    settings.auto_update_ytdlp(app)
    assert app.jobs.get("ytdlp") is None

    app.config.network = True

    def refuse(*args, **kwargs):
        raise settings._UpdateError("PyPI ne répond pas. Réessaie plus tard.")

    monkeypatch.setattr(settings, "_http", refuse)
    monkeypatch.setattr(settings, "ytdlp_version", lambda: "2026.12.6")
    assert settings.auto_update_ytdlp(app) is None
    job = app.jobs.get("ytdlp")
    assert job["status"] == "error" and "PyPI" in job["message"]


# ---------------------------------------------------------------- addresses

def test_addresses_from_ifconfig(app, monkeypatch):
    app.config.port = 8643
    monkeypatch.setattr(settings, "_ifconfig", lambda: IFCONFIG)
    monkeypatch.setattr(settings, "_tailscale_https", lambda port: None)
    assert settings.addresses(app) == [
        {"label": "Ce Mac", "url": "http://127.0.0.1:8643", "secure": False,
         "note": "Sur ce Mac seulement."},
        {"label": "Wi-Fi", "url": "http://192.168.1.42:8643", "secure": False,
         "note": "Même Wi-Fi, Tailscale coupé. Ouvre Melos, mais ne garde pas la musique."},
        {"label": "Réseau local (en7)", "url": "http://10.0.0.9:8643", "secure": False,
         "note": "Même Wi-Fi, Tailscale coupé. Ouvre Melos, mais ne garde pas la musique."},
    ]


def test_the_tailnet_address_comes_first_and_is_the_only_secure_one(app, monkeypatch):
    """L'adresse HTTPS du tailnet est celle qu'on scanne : elle seule installe l'app sur le téléphone
    et garde sa musique. Les autres ouvrent Melos sans rien garder."""
    app.config.port = 8643
    monkeypatch.setattr(settings, "_ifconfig", lambda: IFCONFIG)
    monkeypatch.setattr(settings, "_tailscale_https", lambda port: "https://mac.tail9cb260.ts.net")

    first = settings.addresses(app)[0]
    assert first == {"label": "Tailscale, en HTTPS", "url": "https://mac.tail9cb260.ts.net",
                     "secure": True,
                     "note": "Avec Tailscale allumé, chez toi comme dehors. C'est celle-ci qui installe "
                             "l'app sur le téléphone et qui garde sa musique."}
    assert [a["secure"] for a in settings.addresses(app)].count(True) == 1


def test_addresses_without_ifconfig(app, monkeypatch):
    def boom():
        raise OSError("ifconfig missing")

    monkeypatch.setattr(settings, "_ifconfig", boom)
    monkeypatch.setattr(settings, "_tailscale_https", lambda port: None)
    assert settings.addresses(app) == [
        {"label": "Ce Mac", "url": f"http://127.0.0.1:{app.config.port}", "secure": False,
         "note": "Sur ce Mac seulement."}]

    monkeypatch.setattr(settings, "_ifconfig", lambda: "")
    assert len(settings.addresses(app)) == 1


def test_a_closed_lan_hides_the_wifi_address_but_not_the_tailnet(app, monkeypatch):
    app.config.port = 8643
    monkeypatch.setattr(settings, "_ifconfig", lambda: IFCONFIG)
    monkeypatch.setattr(settings, "_tailscale_https", lambda port: "https://mac.tail9cb260.ts.net")

    labels = [a["label"] for a in settings.addresses(app, lan_open=False)]

    assert labels == ["Tailscale, en HTTPS", "Ce Mac"]


TAILSCALE_TWO_PORTS = {
    "TCP": {"443": {"HTTPS": True}, "8443": {"HTTPS": True}},
    "Web": {
        "macbook.tail9cb260.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:9120"}}},
        "macbook.tail9cb260.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8642"}}},
    },
}


def _fake_tailscale(monkeypatch, serve):
    """Remplace les deux commandes tailscale et vide le cache d’adresse."""
    answers = {"status": {"Self": {"DNSName": "macbook.tail9cb260.ts.net."}}, "serve": serve}
    monkeypatch.setattr(settings, "_tailscale_json", lambda *args: answers.get(args[0], {}))
    monkeypatch.setattr(settings, "_TAILSCALE_CACHE", {})


def test_tailscale_https_has_no_port_when_published_on_443(monkeypatch):
    """Un relais sur 443 donne l’adresse nue : c’était la seule forme avant le 16 décembre 2026."""
    _fake_tailscale(monkeypatch, {"TCP": {"443": {"HTTPS": True}}, "Web": {
        "macbook.tail9cb260.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8642"}}}}})

    assert settings._tailscale_https(8642) == "https://macbook.tail9cb260.ts.net"


@pytest.mark.parametrize("port, expected", [
    (8642, "https://macbook.tail9cb260.ts.net:8443"),
    (9120, "https://macbook.tail9cb260.ts.net"),
    (9999, None),
])
def test_tailscale_https_keeps_the_published_port(monkeypatch, port, expected):
    """Le 16 décembre 2026, 443 publie Hermes (9120) et Melos vit sur 8443 : l’adresse doit porter
    le port de la clé Web, sinon les Réglages annoncent l’adresse d’une autre application."""
    _fake_tailscale(monkeypatch, TAILSCALE_TWO_PORTS)

    assert settings._tailscale_https(port) == expected


def test_tailscale_https_cache_keeps_one_address_per_port(monkeypatch):
    """Le cache garde une adresse par port : dans la même minute, 9120 puis 9999 ne doivent pas
    recevoir celle de 8642. Défaut vu sur la vraie sortie de `tailscale serve status` : le cache
    unique rendait 8443 pour tous les ports."""
    _fake_tailscale(monkeypatch, TAILSCALE_TWO_PORTS)

    assert settings._tailscale_https(8642) == "https://macbook.tail9cb260.ts.net:8443"
    assert settings._tailscale_https(9120) == "https://macbook.tail9cb260.ts.net"
    assert settings._tailscale_https(9999) is None


# ---------------------------------------------------------------- routes

def test_settings_routes(client):
    status, body = client.get("/api/settings")
    assert status == 200 and body["radar_days"] == 30 and body["addresses"][0]["label"] == "Ce Mac"

    status, body = client.patch("/api/settings", {"radar_days": 45})
    assert status == 200 and body["radar_days"] == 45
    assert client.get("/api/settings")[1]["radar_days"] == 45

    status, body = client.patch("/api/settings", {"radar_days": 6})
    assert status == 422 and body["error"]["code"] == "radar_days_invalid"


def test_settings_music_dir_route(client, tmp_path):
    target = tmp_path / "musique-route"
    status, body = client.patch("/api/settings", {"music_dir": str(target)})
    assert status == 200 and body["music_dir"] == str(target.resolve())
    assert target.is_dir()


def test_restart_sets_the_flag_and_answers(client, app):
    status, body = client.post("/api/settings/restart")
    assert status == 200 and body == {"ok": True}
    assert app.restart_requested is True


def test_ytdlp_update_route(app, client, monkeypatch):
    wheel = _make_wheel("2027.1.1")
    ejs_wheel = _make_wheel("1.0.0", "yt-dlp-ejs")
    fake, _served = _serve({"yt-dlp": ("2027.1.1", wheel),
                            "yt-dlp-ejs": ("1.0.0", ejs_wheel)})
    monkeypatch.setattr(settings, "_http", fake)
    monkeypatch.setattr(settings, "ytdlp_version", lambda: "2026.12.6")
    status, body = client.post("/api/settings/ytdlp/update")
    assert status == 200 and body["job"]["status"] in ("running", "done")
    job = _wait_job(app)
    assert job["status"] == "done"
    state = client.get("/api/settings")[1]
    assert state["ytdlp"]["installed"] == "2027.1.1" and state["ytdlp"]["restart_required"] is True
