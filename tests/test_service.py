"""Serveur permanent : contenu du LaunchAgent, installation, désinstallation, état."""
from __future__ import annotations

import plistlib
from types import SimpleNamespace

import pytest

from melos import service


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    """Un bundle crédible et un launchctl qui répond sans toucher au système."""
    server_dir = tmp_path / "Melos.app/Contents/Resources/server"
    (server_dir / "melos").mkdir(parents=True)
    site = tmp_path / "Melos.app/Contents/Resources/site-packages"
    site.mkdir()
    monkeypatch.setattr(service, "bundle_paths", lambda: (tmp_path / "python3", server_dir, site))
    monkeypatch.setattr(service, "plist_path", lambda: tmp_path / "LaunchAgents" / f"{service.LABEL}.plist")
    calls: list[list[str]] = []

    def runner(args):
        calls.append(args)
        return 0, ""

    monkeypatch.setattr(service, "_run", runner)
    return {"dir": server_dir, "site": site, "calls": calls, "tmp": tmp_path}


def test_plist_contents(fake):
    payload = service.build_plist(python=fake["tmp"] / "python3", server_dir=fake["dir"],
                                  site_packages=fake["site"], port=8642,
                                  data_dir=fake["tmp"] / "data", music_dir=fake["tmp"] / "music")
    assert payload["Label"] == "fr.aurelientrouble.melos.server"
    assert payload["ProgramArguments"][:3] == [str(fake["tmp"] / "python3"), "-m", "melos"]
    assert payload["ProgramArguments"][-2:] == ["--port", "8642"]
    assert payload["EnvironmentVariables"]["PYTHONPATH"] == f"{fake['dir']}:{fake['site']}"
    assert payload["EnvironmentVariables"]["MELOS_DATA"].endswith("/data")
    assert payload["KeepAlive"] is True and payload["RunAtLoad"] is True
    assert payload["StandardErrorPath"].endswith("service.log")
    assert payload["ThrottleInterval"] >= 10


def _app(tmp_path):
    return SimpleNamespace(config=SimpleNamespace(port=8642, data_dir=tmp_path / "data"),
                           music_dir=lambda: tmp_path / "music")


def test_install_writes_and_loads(fake):
    status = service.install(_app(fake["tmp"]))
    path = fake["tmp"] / "LaunchAgents" / f"{service.LABEL}.plist"
    assert path.exists()
    with open(path, "rb") as handle:
        assert plistlib.load(handle)["Label"] == service.LABEL
    commands = [c[1] for c in fake["calls"]]
    assert "bootout" in commands and "bootstrap" in commands
    assert status["enabled"] is True


def test_install_outside_the_bundle_refuses(app, monkeypatch):
    monkeypatch.setattr(service, "bundle_paths", lambda: None)
    with pytest.raises(service.ServiceError, match="application macOS"):
        service.install(app)


def test_install_cleans_up_when_macos_refuses(fake, monkeypatch):
    monkeypatch.setattr(service, "_run", lambda args: (1, "Bootstrap failed: 5: Input/output error"))
    with pytest.raises(service.ServiceError, match="refusé"):
        service.install(_app(fake["tmp"]))
    assert not (fake["tmp"] / "LaunchAgents" / f"{service.LABEL}.plist").exists()


def test_uninstall_removes_everything(fake):
    path = fake["tmp"] / "LaunchAgents" / f"{service.LABEL}.plist"
    path.parent.mkdir(parents=True)
    path.write_text("x")
    status = service.uninstall()
    assert not path.exists()
    assert status["enabled"] is False


def test_status_reads_launchctl(fake, monkeypatch):
    path = fake["tmp"] / "LaunchAgents" / f"{service.LABEL}.plist"
    path.parent.mkdir(parents=True)
    path.write_text("x")
    monkeypatch.setattr(service, "_run", lambda args: (0, "{\n\tstate = running\n\tpid = 4242\n}\n"))
    status = service.status()
    assert status["enabled"] is True and status["running"] is True and status["pid"] == 4242


def test_status_without_plist(fake):
    status = service.status()
    assert status["enabled"] is False and status["running"] is False and status["pid"] is None


def test_kickstart_reports_failure(monkeypatch):
    monkeypatch.setattr(service, "_run", lambda args: (1, "Could not find service"))
    with pytest.raises(service.ServiceError, match="Redémarrage"):
        service.kickstart()


def test_route_shape_and_refusal(client):
    status, body = client.get("/api/service")
    assert status == 200
    assert set(body) >= {"available", "enabled", "running", "label"}
    assert body["label"] == service.LABEL
    # hors bundle, l’installation est refusée proprement
    status, body = client.post("/api/service/install", {})
    assert status == 422
    assert body["error"]["code"] == "service_refused"


# ---------------------------------------------------------------- réparation (A9)

def test_repair_refuses_outside_the_app(client, monkeypatch):
    """Sans MELOS_BUNDLE, rien ne prouve qu’un bundle livré tourne : la route refuse en 409."""
    monkeypatch.delenv("MELOS_BUNDLE", raising=False)
    status, body = client.post("/api/service/repair", {})
    assert status == 409
    assert body["error"]["code"] == "not_bundle"
    assert body["error"]["message"] == "La réparation n’est possible que depuis l’application Melos."


def test_repair_rewrites_the_plist_and_reloads_the_agent(fake, monkeypatch):
    monkeypatch.setenv("MELOS_BUNDLE", "1")
    path = fake["tmp"] / "LaunchAgents" / f"{service.LABEL}.plist"

    status = service.repair(_app(fake["tmp"]))

    assert path.exists()
    with open(path, "rb") as handle:
        payload = plistlib.load(handle)
    assert payload["Label"] == service.LABEL
    assert payload["ProgramArguments"][-2:] == ["--port", "8642"]
    commands = [call[1] for call in fake["calls"]]
    assert commands.count("bootout") == 1 and commands.count("bootstrap") == 1
    assert status["enabled"] is True


def test_repair_route_from_the_app_writes_the_agent(fake, client, monkeypatch):
    monkeypatch.setenv("MELOS_BUNDLE", "1")

    status, body = client.post("/api/service/repair", {})

    assert status == 200 and body["label"] == service.LABEL
    assert (fake["tmp"] / "LaunchAgents" / f"{service.LABEL}.plist").exists()
