"""Le logo de l’interface : sa fenêtre de dessin contient les cinq barres en entier.

Un `viewBox` trop étroit rogne les barres du bord : elles paraissent alors plus étroites que les autres, et
le logo a l’air cassé. C’est arrivé le 9 décembre 2026 (fenêtre 18 à 82 pour des barres de 15 à 85 : les deux
barres du bord mesuraient 44 px sur le rendu, contre 62 pour les autres). Ce test lit la géométrie de `Logo`
et celle de `scripts/make_icons.py`, et refuse une fenêtre qui couperait une barre.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "static" / "js" / "ui.js"
ICONS = ROOT / "scripts" / "make_icons.py"


def _window(text: str) -> tuple[float, float, float, float]:
    found = re.search(r'viewBox="(-?[\d.]+) (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)"', text)
    if not found:
        raise AssertionError("viewBox introuvable")
    x, y, w, h = (float(v) for v in found.groups())
    return x, y, w, h


def _fits(where: str, window: tuple[float, float, float, float], bars: list[tuple[int, int]],
          width: float, foot: float) -> None:
    bx, by, bw, bh = window
    for cx, top in bars:
        left, right = cx - width / 2, cx + width / 2
        assert left >= bx, f"{where} : la barre de {cx} commence à {left}, hors de la fenêtre ({bx})"
        assert right <= bx + bw, f"{where} : la barre de {cx} finit à {right}, hors de la fenêtre ({bx + bw})"
        assert top >= by, f"{where} : la barre de {cx} commence à {top}, au-dessus de la fenêtre ({by})"
        assert foot <= by + bh, f"{where} : les barres descendent à {foot}, sous la fenêtre ({by + bh})"


def test_logo_window_holds_every_bar():
    """La marque de l’interface (`Logo`, ui.js) ne rogne aucune barre."""
    source = UI.read_text(encoding="utf-8")
    start = source.index("export function Logo()")
    block = source[start:source.index("</span>`;", start)]
    pairs = [(int(a), int(b)) for a, b in re.findall(r"\[(\d+), (\d+)\]", block)]
    assert len(pairs) == 5, f"cinq barres attendues dans Logo, {len(pairs)} trouvées"
    _fits("ui.js, Logo", _window(block), pairs, width=10, foot=82)


def test_icon_source_window_holds_every_bar():
    """La source du signe (`sign.svg`, écrite par make_icons.py) ne rogne aucune barre."""
    source = ICONS.read_text(encoding="utf-8")
    line = next((l for l in source.splitlines() if '"sign.svg"' in l), None)
    assert line, "la ligne de sign.svg est introuvable dans make_icons.py"
    bars_line = next(l for l in source.splitlines() if l.startswith("BARS ="))
    pairs = [(int(a), int(b)) for a, b in re.findall(r"\((\d+), (\d+)\)", bars_line)]
    width = re.search(r"^WIDTH = ([\d.]+)", source, re.M)
    foot = re.search(r"^FOOT = ([\d.]+)", source, re.M)
    assert width and foot, "WIDTH et FOOT sont introuvables dans make_icons.py"
    _fits("make_icons.py, sign.svg", _window(line), pairs, width=float(width.group(1)), foot=float(foot.group(1)))
