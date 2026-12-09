"""G8 : le cœur est l’icône de la Bibliothèque (décision d’Aurélien du 9 décembre 2026).

La Bibliothèque est la liste des titres aimés : le cœur qui aime un titre, un album ou un artiste la
désigne aussi dans la navigation (barre latérale du Mac, onglets de l’iPhone, boutons qui y mènent), et
le libellé « Bibliothèque » reste. L’ancien pictogramme `library` (trois traits) est retiré d’`icons.js` :
le test refuse son retour, et vérifie que chaque lien vers la Bibliothèque qui porte une icône porte le
cœur. Le parcours `scripts/qa_flow_artist_header.js` le vérifie à l’écran.
"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "static" / "js"

# Une icône nommée « library », sous les trois formes qu’emploient les vues.
LIBRARY_ICON = re.compile(r"""name=["']library["']|icon[:=]\s*["']library["']""")


def _sources():
    for path in sorted(JS.rglob("*.js")):
        if "vendor" in path.parts:
            continue
        yield path, path.read_text(encoding="utf-8")


def test_the_three_line_library_glyph_is_gone():
    icons = (JS / "icons.js").read_text(encoding="utf-8")
    assert not re.search(r"^\s*library:", icons, re.M), "le pictogramme `library` est revenu dans icons.js"
    hits = [f"{p.relative_to(JS)}:{n}" for p, text in _sources()
            for n, line in enumerate(text.splitlines(), 1) if LIBRARY_ICON.search(line)]
    assert not hits, "icône `library` encore employée : " + ", ".join(hits)


def test_every_iconed_link_to_the_library_wears_the_heart():
    # Un lien `href=${link('/bibliotheque')}` dont le contenu commence par une icône : ce doit être le cœur.
    link_then_icon = re.compile(r"href=\$\{link\('/bibliotheque'\)\}><\$\{Icon\} name=\"([\w-]+)\"")
    seen = []
    for path, text in _sources():
        for n, line in enumerate(text.splitlines(), 1):
            m = link_then_icon.search(line)
            if m:
                seen.append((f"{path.relative_to(JS)}:{n}", m.group(1)))
    assert len(seen) >= 2, f"les boutons qui mènent à la Bibliothèque ont disparu ? {seen}"
    wrong = [where for where, icon in seen if icon != "heart"]
    assert not wrong, "lien vers la Bibliothèque sans le cœur : " + ", ".join(wrong)


def test_navigation_uses_the_heart_and_keeps_the_name():
    app = (JS / "app.js").read_text(encoding="utf-8")
    tab = re.search(r"\{ name: 'library', path: '/bibliotheque', label: '([^']+)', icon: '([\w-]+)', iconOn: '([\w-]+)'", app)
    assert tab, "onglet Bibliothèque introuvable dans TABS"
    assert tab.groups() == ("Bibliothèque", "heart", "heart-fill")
    side = re.search(r'<\$\{NavItem\} path="/bibliotheque" icon="([\w-]+)" iconOn="([\w-]+)" label="([^"]+)"', app)
    assert side, "entrée Bibliothèque de la barre latérale introuvable"
    assert side.groups() == ("heart", "heart-fill", "Bibliothèque")
