"""Surveillance de la coque : un serveur lancé par l’application ne lui survit pas.

La coque macOS pose `MELOS_PARENT_PID` en lançant `python -m melos` : si elle meurt sans avoir pu
arrêter son enfant (SIGKILL, panique), le serveur voit ce pid disparaître et sort seul au lieu de
garder le port. Lancé par launchd (serveur permanent) ou à la main, la variable est absente et
rien n’est surveillé : le même serveur doit continuer à vivre.

Les tests démarrent le vrai serveur, sur un port libre choisi par le système, avec une base
jetable. Ni 8642 (la vraie bibliothèque) ni 8766 (la QA) ne sont jamais touchés.
"""
from __future__ import annotations

import http.client
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from melos import server

ROOT = Path(__file__).resolve().parent.parent
# Ports réservés : celui du vrai Melos et celui de la QA d’Aurélien.
RESERVED_PORTS = {8642, 8766}


def free_port() -> int:
    """Un port libre attribué par le système, hors des deux ports réservés."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert port not in RESERVED_PORTS
    return port


def dead_pid() -> int:
    """Le pid d’un processus récolté : il a existé, il ne désigne plus rien."""
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def start_server(tmp_path: Path, port: int, extra_env: dict[str, str]) -> subprocess.Popen:
    """Le vrai `python -m melos`, sans réseau ni tâches de fond, journal dans le dossier jetable."""
    env = {key: value for key, value in os.environ.items() if key != server.PARENT_ENV}
    env["PYTHONPATH"] = str(ROOT)
    env["PYTHONUNBUFFERED"] = "1"
    env.update(extra_env)
    log = open(tmp_path / "server.log", "wb")
    return subprocess.Popen(
        [sys.executable, "-m", "melos", "--host", "127.0.0.1", "--port", str(port),
         "--data-dir", str(tmp_path / "data"), "--music-dir", str(tmp_path / "music"),
         "--no-background", "--offline"],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
    )


def stop(proc: subprocess.Popen) -> None:
    """Aucun serveur ne doit rester derrière un test, même quand l’assertion a échoué avant."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def log_text(tmp_path: Path) -> str:
    path = tmp_path / "server.log"
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def wait_health(port: int, timeout: float = 15.0) -> None:
    """Attend que le serveur réponde vraiment, pour distinguer « vivant » de « pas encore lancé »."""
    deadline = time.monotonic() + timeout
    last = "aucune tentative"
    while time.monotonic() < deadline:
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            conn.request("GET", "/api/health")
            response = conn.getresponse()
            body = response.read()
            conn.close()
            if response.status == 200 and b"Melos" in body:
                return
            last = f"HTTP {response.status} {body[:120]!r}"
        except OSError as exc:
            last = str(exc)
        time.sleep(0.1)
    raise AssertionError(f"le serveur n’a pas répondu sur le port {port} : {last}")


# ---------------------------------------------------------------- la décision


def test_parent_alive_with_the_current_process():
    """Le pid courant existe : la surveillance ne doit pas arrêter un serveur en pleine vie."""
    assert server.parent_alive(os.getpid()) is True


def test_parent_alive_with_a_dead_pid():
    """Un pid récolté n’existe plus : c’est ce que voit le serveur quand la coque meurt."""
    assert server.parent_alive(dead_pid()) is False


def test_parent_pid_ignores_what_is_not_a_shell(monkeypatch):
    """Sans variable (launchd, ligne de commande), rien n’est surveillé : le serveur permanent vit."""
    monkeypatch.delenv(server.PARENT_ENV, raising=False)
    assert server.parent_pid() is None
    assert server.parent_pid("") is None
    assert server.parent_pid("pas un pid") is None
    assert server.parent_pid("0") is None
    assert server.parent_pid(str(os.getpid())) == os.getpid()


# ---------------------------------------------------------------- le vrai serveur


def test_server_exits_alone_when_its_parent_is_gone(tmp_path):
    """Coque morte : le serveur ne doit pas garder le port, il sort seul et proprement."""
    port = free_port()
    proc = start_server(tmp_path, port, {server.PARENT_ENV: str(dead_pid())})
    try:
        code = proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        stop(proc)
        raise AssertionError("le serveur a survécu à la disparition de sa coque "
                             f"(10 s dépassées)\n{log_text(tmp_path)}") from None
    finally:
        stop(proc)
    assert code == 0, f"sortie {code} au lieu d’un arrêt propre\n{log_text(tmp_path)}"
    assert "a disparu" in log_text(tmp_path)


def test_server_stays_alive_without_the_variable(tmp_path):
    """Sans MELOS_PARENT_PID, le serveur permanent n’a aucune raison de s’arrêter."""
    port = free_port()
    proc = start_server(tmp_path, port, {})
    try:
        wait_health(port)
        time.sleep(3.0)  # plus que l’intervalle de surveillance (2 s)
        assert proc.poll() is None, f"le serveur s’est arrêté tout seul\n{log_text(tmp_path)}"
        wait_health(port)  # et il sert toujours
    finally:
        stop(proc)
