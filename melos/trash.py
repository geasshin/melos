"""Mettre un fichier à la corbeille du Mac, jamais l’effacer.

Melos ne détruit aucun morceau : il le confie à la corbeille du Finder, d’où il se restaure.
`/usr/bin/trash` (macOS 15 et plus) le fait sans ouvrir d’application ; le Finder par
AppleScript reste le recours des Mac plus anciens. Si les deux échouent, `TrashError` remonte
et l’appelant n’a rien supprimé : le fichier est toujours là, sa ligne aussi.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

TRASH_BIN = "/usr/bin/trash"
TIMEOUT_SECONDS = 30
MESSAGE = "Impossible de mettre le fichier à la corbeille. Rien n’a été supprimé."


class TrashError(RuntimeError):
    """Le fichier n’a pas pu rejoindre la corbeille ; il n’a pas été supprimé."""


def apple_script(path: str) -> str:
    """La commande du Finder, chemin échappé pour une chaîne AppleScript."""
    escaped = str(path).replace("\\", "\\\\").replace('"', '\\"')
    return f'tell application "Finder" to delete (POSIX file "{escaped}")'


def _ran(cmd: list[str]) -> bool:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def commands(path: str) -> list[list[str]]:
    """Les commandes essayées, dans l’ordre : l’outil du système, puis le Finder."""
    tries: list[list[str]] = []
    if os.path.isfile(TRASH_BIN):
        tries.append([TRASH_BIN, path])
    tries.append(["/usr/bin/osascript", "-e", apple_script(path)])
    return tries


def move_to_trash(path: str | os.PathLike) -> None:
    """Déplace un fichier vers la corbeille du Mac.

    Un fichier déjà absent n’est pas une erreur : l’appelant voulait qu’il quitte le dossier,
    c’est déjà le cas. Tout autre échec lève `TrashError` et laisse le fichier en place.
    """
    target = str(path)
    if not target or not Path(target).is_file():
        if Path(target).exists():
            raise TrashError(MESSAGE)  # un dossier n’est pas un morceau : on n’y touche pas
        return

    for cmd in commands(target):
        if _ran(cmd) and not Path(target).exists():
            return
    # Le code de sortie ne suffit pas toujours : c’est le dossier qui dit si le fichier est parti.
    raise TrashError(MESSAGE)
