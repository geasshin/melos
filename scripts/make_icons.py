"""Les icônes de Melos, depuis une seule géométrie : le logo « égaliseur » (G7, choisi par Aurélien le
9 décembre 2026), cinq barres posées sur une ligne dont les sommets dessinent un M, blanc sur une couleur vive.

Écrit les sources SVG dans `static/icons/` ; `scripts/render_icons.js` (playwright-cli) les rend en PNG,
y compris les deux icônes Apple de la racine (`static/apple-touch-icon.png` et
`static/apple-touch-icon-precomposed.png`), qu’iOS demande à ces adresses.
Bibliothèque standard seulement.

    python3 scripts/make_icons.py
    playwright-cli -s=icons run-code --filename=scripts/render_icons.js

Le fond et l’encre se changent ici, en un endroit : `BG`, `INK`.
"""
from __future__ import annotations

import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "icons"
SRC = OUT / "src"

BG = "#1DB954"     # la couleur du logo (ancien vert de Spotify, choix d’Aurélien le 16 décembre 2026 au soir ;
                   # #1ED760 jusque-là, que le Dock de macOS éclaircissait en menthe pâle), même valeur que --logo dans static/css/melos.css
INK = "#F2F2F2"    # le signe, blanc cassé (choix d’Aurélien, 16 décembre 2026 au soir) : même valeur que --logo-ink dans static/css/melos.css
                   # (barres noires jusqu’au 16 décembre 2026 : noires sur noir quand iOS ou macOS
                   # assombrissent l’icône, docs/design/icone-sombre/, option A)

# Le signe dans une boîte de 100 : (x du centre, haut) de chaque barre, pied commun, largeur.
BARS = [(20, 18), (35, 34), (50, 52), (65, 34), (80, 18)]
FOOT = 82
WIDTH = 10


def sign(ink: str = INK) -> str:
    return "".join(
        f'<rect x="{x - WIDTH / 2}" y="{top}" width="{WIDTH}" height="{FOOT - top}" rx="{WIDTH / 2}" fill="{ink}"/>'
        for x, top in BARS)


def placed(scale: float, size: float = 100, ox: float = 0, oy: float = 0) -> str:
    """Le signe centré dans un carré de `size` à (ox, oy), à `scale` de son côté (le signe occupe 18 à 82)."""
    k = size * scale / 64
    tx = ox + size / 2 - 50 * k
    ty = oy + size / 2 - 50 * k
    return f'<g transform="translate({tx:.2f} {ty:.2f}) scale({k:.4f})">{sign()}</g>'


def squircle(x: float, y: float, size: float, n: float = 5.0, steps: int = 240) -> str:
    """Carré arrondi continu (superellipse d’exposant 5), proche du masque des icônes d’Apple."""
    r = size / 2
    cx, cy = x + r, y + r
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c, s = math.cos(t), math.sin(t)
        pts.append((cx + r * math.copysign(abs(c) ** (2 / n), c), cy + r * math.copysign(abs(s) ** (2 / n), s)))
    return "M" + " L".join(f"{px:.1f} {py:.1f}" for px, py in pts) + " Z"


def main() -> None:
    SRC.mkdir(parents=True, exist_ok=True)
    sources = {
        # Favicon et onglets : la tuile arrondie, comme dans le Dock.
        OUT / "icon.svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                          f'<rect width="100" height="100" rx="22.5" fill="{BG}"/>{placed(.62)}</svg>',
        # iPhone et Android posent leur propre masque : carré plein.
        SRC / "square.svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                            f'<rect width="100" height="100" fill="{BG}"/>{placed(.62)}</svg>',
        # Masquable : le signe tient dans la zone sûre (cercle de 80 %).
        SRC / "maskable.svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                              f'<rect width="100" height="100" fill="{BG}"/>{placed(.5)}</svg>',
        # macOS : toile de 1 024, corps de 824 à (100, 100), ombre légère, coins transparents.
        SRC / "macos.svg": (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><defs>'
            '<filter id="sh" x="-10%" y="-10%" width="120%" height="125%">'
            '<feDropShadow dx="0" dy="12" stdDeviation="14" flood-color="#000" flood-opacity=".32"/></filter></defs>'
            f'<path d="{squircle(100, 100, 824)}" fill="{BG}" filter="url(#sh)"/>{placed(.6, 824, 100, 100)}</svg>'),
        # La marque à côté du mot Melos (app.js, home.js) : le signe seul, l’encre suit le CSS.
        # Même fenêtre que la marque de l’interface (`Logo`, ui.js) : les cinq barres entières, de 15 à 85.
        SRC / "sign.svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="14 17 72 66">{sign("currentColor")}</svg>',
    }
    for path, text in sources.items():
        path.write_text(text + "\n", encoding="utf-8")
        print("écrit :", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
