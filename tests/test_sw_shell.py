"""Le service worker met en cache, à l’installation, tout ce dont l’interface a besoin pour s’ouvrir.

Après une mise à jour, l’ancien cache est effacé et le nouveau ne contient que la liste SHELL : un
module absent de la liste manque si l’app s’ouvre hors connexion avant de l’avoir rechargé, et un
import manquant au démarrage laisse l’écran vide. Tout fichier .js, .mjs et .css de static/ doit donc
y figurer, et rien de ce qu’elle cite ne doit manquer sur le disque.
"""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"


def _shell() -> set[str]:
    text = (STATIC / "sw.js").read_text(encoding="utf-8")
    block = text[text.index("const SHELL"):text.index("];", text.index("const SHELL"))]
    return set(re.findall(r"'(/[^']*)'", block))


def _assets() -> set[str]:
    return {"/" + p.relative_to(STATIC).as_posix() for p in STATIC.rglob("*")
            if p.is_file() and p.suffix in {".js", ".mjs", ".css"} and p.name != "sw.js"}


def test_every_script_and_stylesheet_is_precached():
    missing = sorted(_assets() - _shell())
    assert not missing, f"absents de SHELL dans static/sw.js : {missing}"


def test_shell_lists_only_existing_files():
    absent = sorted(x for x in _shell() if x not in {"/"} and not (STATIC / x.lstrip("/")).is_file())
    assert not absent, f"cités dans SHELL mais introuvables : {absent}"
