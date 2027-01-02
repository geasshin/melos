"""Une seule grammaire pour les lignes de titre (audit du 9 décembre 2026, constats 6, 8 et 10).

La page d’album est la référence : index, pochette, titre et sous-titre, puis la place du cœur, la durée
et le ⋯. La fiche catalogue (`#/disque`) rangeait durée, cœur, ⋯ ; la découverte d’un mix mettait son
cœur à la place du ⋯. Le test lit chaque bloc `.end` d’une ligne qui montre une durée, dans tout le
client : un cœur (bouton ou case) se pose avant la durée, le ⋯ (bouton ou case) après.

Il fige aussi les deux autres points du lot : la coche « Dans tes titres aimés » ne revient pas à la
place de l’artiste, et l’album ouvert dans le panneau du Mac dessine ses lignes avec la ligne de la page
d’album (`AlbumRow`), pas avec un troisième gabarit.
"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "static" / "js"


def end_blocks():
    """(fichier, ligne, contenu) de chaque `<div class="end">…</div>` qui contient une durée."""
    for path in sorted(JS.rglob("*.js")):
        if "vendor" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r'class="end"', text):
            block = text[m.end():text.find("</div>", m.end())]
            if 'class="dur"' in block:
                yield path.relative_to(JS), text.count("\n", 0, m.start()) + 1, block


def test_heart_before_duration_before_more_everywhere():
    blocks = list(end_blocks())
    assert len(blocks) >= 8, blocks   # garde : le motif a trouvé les lignes
    for name, line, block in blocks:
        dur = block.index('class="dur"')
        hearts = [m.start() for m in re.finditer(r"heart", block)]
        mores = [m.start() for m in re.finditer(r"icon-btn more|more-slot", block)]
        assert all(h < dur for h in hearts), f"{name}:{line} : un cœur après la durée"
        assert all(x > dur for x in mores), f"{name}:{line} : un ⋯ avant la durée"


def test_catalogue_row_has_the_album_page_cases():
    text = (JS / "views" / "deezer-album.js").read_text(encoding="utf-8")
    row = text[text.index("function Row("):text.index("export function DeezerAlbumView")]
    # Une ligne absente garde la case du ⋯ : sans elle, cœur et durée sautaient de 44 px.
    assert 'class="more-slot"' in row
    assert "Absent de ta bibliothèque" in row
    assert "Dans tes titres aimés" not in "".join(p.read_text(encoding="utf-8") for p in JS.rglob("*.js"))


def test_panel_album_uses_the_album_page_row():
    text = (JS / "panel.js").read_text(encoding="utf-8")
    pane = text[text.index("function AlbumPane("):text.index("export function Panel(")]
    assert "AlbumRow" in pane and "TrackRow" not in pane


def test_track_row_has_interactive_like_button_in_end():
    text = (JS / "ui.js").read_text(encoding="utf-8")
    fn = text[text.index("export function TrackRow("):text.index("function AwayRow(")]
    end_start = fn.index('class="end"')
    end_block = fn[end_start:fn.index("</div>", end_start)]
    dur = end_block.index('class="dur"')
    for marker in ("icon-btn heart", "setLike", "icon-btn eye is-muted", "setMuted"):
        assert marker in end_block and end_block.index(marker) < dur, f"{marker} absent ou après la durée dans TrackRow"
    mix_text = (JS / "views" / "mix.js").read_text(encoding="utf-8")
    mix_entries = mix_text[mix_text.index("export function MixEntries("):mix_text.index("export function MixView(")]
    assert "heart-slot" not in mix_entries


def test_unlike_does_not_open_confirmation_sheet():
    actions_text = (JS / "actions.js").read_text(encoding="utf-8")
    sheets_text = (JS / "sheets.js").read_text(encoding="utf-8")
    assert "openSheet('unliked'" not in actions_text
    assert "case 'unliked'" not in sheets_text


def test_mobile_row_orders_duration_more_heart():
    css = (JS.parent / "css" / "melos.css").read_text(encoding="utf-8")
    block = css[css.index("@media (max-width: 899px) {\n  .trow:has(.end)"):]
    block = block[:block.index("\n}")]
    for rule in (
        ".trow:has(.heart, .eye, .heart-slot) .end .dur { order: 1; }",
        ".trow:has(.heart, .eye, .heart-slot) .end .more-slot { order: 2; }",
        ".trow:has(.heart, .eye, .heart-slot) .end .heart-slot { order: 3; }",
    ):
        assert rule in block, f"règle mobile manquante dans melos.css : {rule}"
    for path in JS.rglob("*.js"):
        if "vendor" in path.parts:
            continue
        assert "dur-inline" not in path.read_text(encoding="utf-8"), f"dur-inline encore présent dans {path}"
