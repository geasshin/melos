"""Les menus ⋯ s’ouvrent sur leur bouton (chantier H7, 9 décembre 2026).

Le placement se mesure dans un navigateur (scripts/qa_flow_menu_pop.js). Ce qui se contrôle ici sans
navigateur, c’est la règle qui relie un ⋯ à son menu : tout bouton ⋯ se déclare
`aria-haspopup="menu"`. C’est ce qui l’annonce comme un bouton de menu au lecteur d’écran, et c’est ce
que cherche le clic droit d’une zone sans menu propre (en-tête, barre de lecture, mini-lecteur) pour
ouvrir le même menu que lui (sheets.js). Un ⋯ ajouté sans l’attribut s’ouvrirait au clic mais resterait
muet au clic droit.
"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "static" / "js"


def _more_buttons():
    """Chaque bouton qui dessine l’icône ⋯, avec sa balise ouvrante."""
    for p in sorted(JS.rglob("*.js")):
        if "vendor" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        for m in re.finditer(r'name="more"', text):
            start = text.rfind("<button", 0, m.start())
            line = text.count("\n", 0, m.start()) + 1
            yield p.relative_to(JS).as_posix(), line, text[start:m.start()]


def test_there_are_menu_buttons():
    assert sum(1 for _ in _more_buttons()) >= 10


def test_every_more_button_declares_a_menu():
    bad = [f"{rel}:{line}" for rel, line, tag in _more_buttons() if 'aria-haspopup="menu"' not in tag]
    assert not bad, f"bouton ⋯ sans aria-haspopup=\"menu\" : {bad}"


def test_right_click_looks_for_the_same_attribute():
    text = (JS / "sheets.js").read_text(encoding="utf-8")
    assert "const MENU_TRIGGER = '[aria-haspopup=\"menu\"]';" in text
