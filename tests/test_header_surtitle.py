"""G5 : aucun surtitre au-dessus du titre d’une page (décision d’Aurélien du 9 décembre 2026).

Le libellé en petites capitales posé au-dessus du titre (« Mix du jour », « Mon mix », « Playlist »,
« Ton mois », « Ton année », le mode de lecture d’un import Spotify) s’appelait `.kind`, comme les
anciennes cartes de genre de « Nouvelle playlist » : il héritait de leur fond et de leur cadre
(864 × 37 px de `--surface` sur `#/mix/1`). Aurélien n’en veut plus, ni le cadre ni le texte, sur
aucune page. Le test refuse le retour de la classe dans les vues comme dans les feuilles de style :
un libellé réintroduit sous ce nom récupérerait aussi le cadre si quelqu’un ressuscitait la règle.
"""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"

# `class="kind"`, `class="kind …"`, `class="… kind"` dans un gabarit htm.
CLASS_ATTR = re.compile(r"""class=["'`][^"'`]*\bkind\b[^"'`]*["'`]""")
# Un sélecteur `.kind` (pas `.kinds-…`, pas `panel-page-kind`).
CSS_SELECTOR = re.compile(r"(?<![\w-])\.kind(?![\w-])")


def test_no_view_draws_a_header_surtitle():
    hits = []
    for path in sorted((STATIC / "js").rglob("*.js")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if CLASS_ATTR.search(line):
                hits.append(f"{path.relative_to(STATIC)}:{n}: {line.strip()}")
    assert not hits, "surtitre d’en-tête revenu (G5) :\n" + "\n".join(hits)


def test_no_stylesheet_styles_kind():
    hits = []
    for path in sorted((STATIC / "css").rglob("*.css")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if CSS_SELECTOR.search(line):
                hits.append(f"{path.relative_to(STATIC)}:{n}: {line.strip()}")
    assert not hits, "règle `.kind` revenue (G5 : cadre hérité des cartes de genre) :\n" + "\n".join(hits)
