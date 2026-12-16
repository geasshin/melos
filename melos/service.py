"""Serveur permanent : macOS garde Melos en marche, même application fermée.

Le problème : une application web ne peut pas demander à un serveur arrêté de redémarrer, puisque
plus rien n’écoute. Un bouton dans la PWA ne peut donc rien sauver. La solution est l’inverse :
un agent launchd (LaunchAgent) garde `python -m melos` en marche en permanence (au démarrage de
session, après un plantage, après la fermeture de l’application). L’app macOS, au lancement,
sonde le port et s’y connecte au lieu de lancer son propre processus.

    LABEL = "fr.aurelientrouble.melos.server"
    available() -> bool                  vrai dans le bundle Melos.app (Python embarqué)
    bundled() -> bool                    vrai quand la coque macOS a lancé ce processus (MELOS_BUNDLE=1)
    status() -> {"available", "enabled", "running", "pid"}
    install(app) -> status               écrit le plist et charge l’agent
    uninstall() -> status                décharge l’agent et supprime le plist
    kickstart() -> status                redémarre le serveur géré (après une mise à jour)
    repair(app) -> status                réécrit le plist et recharge l’agent (bouton « réparer »)
    build_plist(...) -> dict             le contenu exact, testable sans toucher au système

Le plist est écrit dans ~/Library/LaunchAgents, les journaux dans ~/Library/Logs/Melos/service.log
(séparés de ceux de l’app, pour ne pas mélanger les tentatives quand le port est occupé).
KeepAlive relance le serveur s’il meurt ; tant que l’application tourne avec son propre serveur, les
tentatives échouent (port occupé) et l’agent reprend la main dès que l’application se ferme.
"""
from __future__ import annotations

import logging
import os
import plistlib
import subprocess
import sys
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

LABEL = "fr.aurelientrouble.melos.server"
THROTTLE_SECONDS = 10  # relance rapide après un plantage, sans boucle chaude
LOG_DIR = Path.home() / "Library" / "Logs" / "Melos"


class ServiceError(Exception):
    """L’installation ou la désinstallation a échoué ; le message est montré à l’utilisateur."""


class NotBundledError(ServiceError):
    """La réparation ne se commande que depuis l’application Melos (MELOS_BUNDLE=1)."""


# ---------------------------------------------------------------- chemins

def bundle_paths() -> tuple[Path, Path, Path] | None:
    """(python, dossier du serveur, site-packages) quand on tourne dans Melos.app."""
    python = Path(sys.executable).resolve()
    server_dir = Path(__file__).resolve().parent.parent
    if ".app/Contents/" not in str(python) or "Resources" not in str(server_dir):
        return None
    site_packages = server_dir.parent / "site-packages"
    if not (server_dir / "melos").is_dir() or not site_packages.is_dir() or not python.exists():
        return None
    return python, server_dir, site_packages


def available() -> bool:
    return bundle_paths() is not None


def bundled() -> bool:
    """Vrai quand la coque macOS a lancé ce processus (elle pose MELOS_BUNDLE=1)."""
    return os.environ.get("MELOS_BUNDLE") == "1"


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


# ---------------------------------------------------------------- plist

def build_plist(python: Path, server_dir: Path, site_packages: Path, port: int,
                data_dir: Path, music_dir: Path, log_path: Path | None = None) -> dict[str, Any]:
    """Le contenu du LaunchAgent, sans effet de bord."""
    log_path = log_path or (LOG_DIR / "service.log")
    return {
        "Label": LABEL,
        "ProgramArguments": [str(python), "-m", "melos", "--host", "0.0.0.0", "--port", str(port)],
        "EnvironmentVariables": {
            "PYTHONPATH": f"{server_dir}:{site_packages}",
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "MELOS_DATA": str(data_dir),
            "MELOS_MUSIC": str(music_dir),
            # Le serveur permanent sert la même app : sans ces deux variables, posées par la coque
            # macOS, il refusait d’installer une mise à jour (« ne concerne que l’application »).
            **{key: os.environ[key] for key in ("MELOS_BUNDLE", "MELOS_APP_PATH") if os.environ.get(key)},
        },
        "WorkingDirectory": str(server_dir),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": THROTTLE_SECONDS,
        "ProcessType": "Interactive",
        "StandardOutPath": str(log_path),
        "StandardErrorPath": str(log_path),
    }


def _run(args: list[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=20)
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


def _domain() -> str:
    return f"gui/{os.getuid()}"


# ---------------------------------------------------------------- état

def status() -> dict[str, Any]:
    """Charge et exécution de l’agent, sans rien modifier."""
    path = plist_path()
    enabled = path.exists()
    running = False
    pid = None
    if enabled:
        code, output = _run(["/bin/launchctl", "print", f"{_domain()}/{LABEL}"])
        if code == 0:
            running = "state = running" in output
            for line in output.splitlines():
                stripped = line.strip()
                if stripped.startswith("pid = "):
                    try:
                        pid = int(stripped.split("=", 1)[1].strip())
                    except ValueError:
                        pid = None
                    break
    return {"available": available(), "enabled": enabled, "running": running, "pid": pid,
            "label": LABEL, "plist": str(path) if enabled else None}


# ---------------------------------------------------------------- actions

def install(app) -> dict[str, Any]:
    paths = bundle_paths()
    if paths is None:
        raise ServiceError("Le serveur permanent ne se règle que depuis l’application macOS.")
    python, server_dir, site_packages = paths
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = build_plist(python=python, server_dir=server_dir, site_packages=site_packages,
                          port=app.config.port, data_dir=app.config.data_dir,
                          music_dir=app.music_dir())
    try:
        with open(path, "wb") as handle:
            plistlib.dump(payload, handle)
    except OSError as exc:
        raise ServiceError(f"Écriture impossible de {path} : {exc}") from exc

    # Un agent déjà chargé garde l’ancienne configuration : le décharger d’abord.
    _run(["/bin/launchctl", "bootout", f"{_domain()}/{LABEL}"])
    code, output = _run(["/bin/launchctl", "bootstrap", _domain(), str(path)])
    if code != 0 and "already bootstrapped" not in output.lower():
        path.unlink(missing_ok=True)
        raise ServiceError(f"macOS a refusé l’agent : {output.strip()[:200]}")
    log.info("service installed: %s", path)
    return status()


def uninstall() -> dict[str, Any]:
    path = plist_path()
    _run(["/bin/launchctl", "bootout", f"{_domain()}/{LABEL}"])
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise ServiceError(f"Suppression impossible de {path} : {exc}") from exc
    log.info("service removed: %s", path)
    return status()


def kickstart() -> dict[str, Any]:
    code, output = _run(["/bin/launchctl", "kickstart", "-k", f"{_domain()}/{LABEL}"])
    if code != 0:
        raise ServiceError(f"Redémarrage du service impossible : {output.strip()[:200]}")
    return status()


def repair(app) -> dict[str, Any]:
    """Réécrit le LaunchAgent et le recharge : le geste qui répare un agent disparu ou déchargé.

    Le plist est reconstruit depuis l’application courante puis rechargé (bootout, bootstrap),
    exactement comme une installation. Refusé hors de Melos.app : la route répond alors 409
    `not_bundle`, puisque rien ne prouve qu’un bundle livré tourne.
    """
    if not bundled():
        raise NotBundledError("La réparation n’est possible que depuis l’application Melos.")
    return install(app)
