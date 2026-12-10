"""Cibles tactiles : au doigt, tout bouton offre au moins 44 × 44 px (R5, 9 décembre 2026).

La zone invisible de `melos.css` (`@media (pointer: coarse)`) prolonge la cible sans changer le dessin.
Elle ne couvrait que les petits boutons (`.btn-sm`, 32 px) : les boutons ordinaires (`.btn`, 40 px de
haut) restaient à 40 px sur l’iPhone, mesuré par `elementFromPoint` sur douze routes (« Chercher »,
« Ajouter des titres », « Voir les artistes », « Sauvegarder maintenant »…). Le test lit la feuille de
style : la règle doit viser `.btn` (donc toutes ses tailles) et `.icon-btn`, avec 44 px au minimum.
"""
from __future__ import annotations

import re
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "static" / "css" / "melos.css"


def coarse_blocks(text: str) -> list[str]:
    """Contenu de chaque bloc `@media (pointer: coarse) { … }`, accolades équilibrées."""
    blocks = []
    for m in re.finditer(r"@media \(pointer: coarse\)\s*\{", text):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        blocks.append(text[m.end():i - 1])
    return blocks


def zone_rule(text: str) -> tuple[list[str], str]:
    for block in coarse_blocks(text):
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", block):
            if "44px" in body and "::before" in sel:
                return [s.strip() for s in sel.split(",")], body
    raise AssertionError("aucune zone invisible de 44 px sous (pointer: coarse) dans melos.css")


def test_every_button_gets_a_44px_touch_zone():
    selectors, body = zone_rule(CSS.read_text(encoding="utf-8"))
    # `.seg button` : les onglets de la Bibliothèque, 38 px de bouton dans une pilule de 44 (audit du
    # 9 décembre 2026, constat 12 : les sondes à ±21 px tombaient sur la pilule).
    for needed in (".btn::before", ".icon-btn::before", ".nav-back::before", ".switch::before", ".seg button::before"):
        assert needed in selectors, f"{needed} manque à la zone tactile de 44 px : {selectors}"
    assert re.search(r"width:\s*max\(100%,\s*44px\)", body) and re.search(r"height:\s*max\(100%,\s*44px\)", body), body
