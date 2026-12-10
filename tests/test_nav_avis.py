"""Avis de mise à jour : l'icône du haut (mobile) et la navigation rangée du 10 décembre 2026.

Le Radar quitte la barre latérale (il devient une tuile de l'accueil, autre lot), le bloc des
listes s'appelle « Playlists et mix », la page Radar s'intitule « Radar de sorties », et l'avis
de version du haut n'existe qu'en mobile, à gauche des Téléchargements, en encre d'accent.
Le parcours `scripts/qa_flow_avis.js` le vérifie à l'écran, avec un /api/update simulé.
"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "static" / "js"


def test_the_sidebar_has_no_radar_entry_and_names_playlists_and_mixes():
    app = (JS / "app.js").read_text(encoding="utf-8")
    nav = app.split("<nav>", 1)[1].split("</nav>", 1)[0]
    assert 'path="/radar"' not in nav, "l'entrée Radar est revenue dans la barre latérale"
    assert "<h3>Playlists et mix " in app, "le bloc des listes ne s'appelle pas « Playlists et mix »"


def test_the_radar_page_is_titled_radar_de_sorties():
    radar = (JS / "views" / "radar.js").read_text(encoding="utf-8")
    assert "<h1>Radar de sorties</h1>" in radar
    assert "<h1>Radar</h1>" not in radar


def test_the_mobile_header_shows_the_update_icon_before_downloads():
    """Icône seule, aria-label, vers Réglages, à gauche du bouton Téléchargements."""
    home = (JS / "views" / "home.js").read_text(encoding="utf-8")
    acts = home.split('class="hide-desktop topbar-acts"', 1)[1].split("</div>", 1)[0]
    icon = acts.find("icon-update")
    downloads = acts.find("/telechargements")
    assert icon != -1, "l'icône d'avis de mise à jour manque dans la barre du haut"
    assert downloads != -1 and icon < downloads, "l'icône d'avis doit précéder Téléchargements"
    fragment = acts[icon:downloads]
    assert 'aria-label="Mise à jour de Melos disponible"' in fragment
    assert "href=${link('/reglages')}" in fragment

    css = (JS.parent / "css" / "views-extra.css").read_text(encoding="utf-8")
    rule = re.search(r"\.topbar-acts \.icon-update \{ color: var\((--[\w-]+)\); \}", css)
    assert rule, "la règle d'encre de l'icône d'avis manque"
    assert rule.group(1) in {"--soleil", "--active", "--accent"}, \
        f"l'avis doit porter une encre d'accent, pas {rule.group(1)}"
