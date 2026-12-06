"""Empêche le Mac de s'endormir tant que le serveur tourne.

Sans cela, le Mac s'endort au bout de quelques minutes et l'iPhone perd l'accès du jour au
lendemain. On laisse faire macOS : `caffeinate -i -w <pid>` empêche la veille d'inactivité et
s'arrête tout seul quand le serveur meurt, donc rien ne reste derrière.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess

log = logging.getLogger(__name__)


class KeepAwake:
    def __init__(self, spawn=None, which=None):
        self._child = None
        self._spawn = spawn or subprocess.Popen
        self._which = which or shutil.which

    @property
    def active(self) -> bool:
        return self._child is not None and self._child.poll() is None

    def ensure(self, enabled: bool) -> bool:
        """Active ou coupe l'empêchement de veille ; rend l'état réellement obtenu."""
        if not enabled:
            self.stop()
            return False
        if self.active:
            return True
        binary = self._which("caffeinate")
        if not binary:
            return False
        try:
            self._child = self._spawn(
                [binary, "-i", "-w", str(os.getpid())],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            log.warning("caffeinate indisponible : %s", exc)
            self._child = None
            return False
        log.info("Veille empêchée pendant la durée du serveur (pid %s)", os.getpid())
        return True

    def stop(self) -> None:
        child, self._child = self._child, None
        if child is None:
            return
        try:
            child.terminate()
            child.wait(timeout=3)
        except Exception:  # noqa: BLE001 - un enfant déjà mort ne doit rien casser
            pass
