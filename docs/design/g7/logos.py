"""G7 · trois directions de logo pour Melos, écrites en SVG depuis une seule géométrie.

Rien de ce script ne sert l’application : il écrit des fichiers de proposition dans
`docs/design/g7/svg/`. La lettre de la direction A vient de la police de l’interface
(`static/fonts/melos-cond-latin.woff2`, Sofia Sans Extra Condensed, OFL), instanciée à la graisse
900 et convertie en tracés : le logo ne dépend d’aucune police installée.

Dépendances : fontTools et brotli (lecture du woff2). Ce ne sont pas des dépendances du projet ;
lancer depuis un environnement jetable :

    python3 -m venv /tmp/g7 && /tmp/g7/bin/pip install fonttools brotli
    /tmp/g7/bin/python docs/design/g7/logos.py

Grille macOS : toile de 1 024, corps en carré arrondi continu de 824 à (100, 100), ombre portée
légère. iPhone : carré plein de 1 024, sans coins (iOS pose son propre masque).
"""

from __future__ import annotations

import math
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent / "svg"
FONT = ROOT / "static/fonts/melos-cond-latin.woff2"

CANVAS = 1024
BODY = 824            # côté du carré arrondi, grille des icônes macOS
INSET = (CANVAS - BODY) / 2

GRAPHITE = "#141518"
CHALK = "#F1F0EC"


# ------------------------------------------------------------------ formes
def squircle(x: float, y: float, size: float, n: float = 5.0, steps: int = 240) -> str:
    """Carré arrondi continu (superellipse d’exposant 5), proche du masque des icônes d’Apple."""
    a = size / 2
    cx, cy = x + a, y + a
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c, s = math.cos(t), math.sin(t)
        px = cx + a * math.copysign(abs(c) ** (2 / n), c)
        py = cy + a * math.copysign(abs(s) ** (2 / n), s)
        pts.append(f"{px:.2f},{py:.2f}")
    return "M" + " L".join(pts) + " Z"


def glyph_path(char: str, wght: int, cap_target: float, cx: float, cy: float) -> str:
    """Contour d’un caractère de la police de l’interface, mis à l’échelle et centré sur (cx, cy)."""
    font = TTFont(FONT)
    font = instancer.instantiateVariableFont(font, {"wght": wght})
    gs = font.getGlyphSet()
    name = font.getBestCmap()[ord(char)]
    bp = BoundsPen(gs)
    gs[name].draw(bp)
    x0, y0, x1, y1 = bp.bounds
    k = cap_target / (y1 - y0)
    # Axe y de la police vers le haut ; celui du SVG vers le bas.
    dx = cx - (x0 + x1) / 2 * k
    dy = cy + (y0 + y1) / 2 * k
    pen = SVGPathPen(gs, ntos=lambda v: f"{v:.1f}")
    gs[name].draw(TransformPen(pen, (k, 0, 0, -k, dx, dy)))
    return pen.getCommands()


# ------------------------------------------------------------------ les trois signes
# Chaque signe est dessiné dans le repère de la toile de 1 024, centré sur (512, 512), et rendu
# comme un fragment SVG qui prend sa couleur en paramètre : la même géométrie sert l’icône, la
# version monochrome et la marque de la barre latérale.

def sign_A(color: str) -> str:
    """A · Capitale : le M de la police des titres, graisse 900, hauteur de capitale 48 % du corps."""
    d = glyph_path("M", 900, BODY * 0.48, 512, 512)
    return f'<path d="{d}" fill="{color}"/>'


def sign_B(color: str) -> str:
    """B · Arches : un m minuscule fait de deux arches d’un seul trait, sans empattement."""
    w = BODY * 0.105                    # épaisseur du trait
    width = BODY * 0.60                 # encombrement total, trait compris
    height = BODY * 0.42
    left = 512 - width / 2 + w / 2      # axes des trois jambages
    right = 512 + width / 2 - w / 2
    mid = (left + right) / 2
    r = (mid - left) / 2
    top = 512 - height / 2 + w / 2      # sommet des arches (axe du trait)
    base = 512 + height / 2
    shoulder = top + r
    d = (f"M{left:.1f},{base:.1f} L{left:.1f},{shoulder:.1f} "
         f"A{r:.1f},{r:.1f} 0 0 1 {mid:.1f},{shoulder:.1f} L{mid:.1f},{base:.1f} "
         f"M{mid:.1f},{shoulder:.1f} A{r:.1f},{r:.1f} 0 0 1 {right:.1f},{shoulder:.1f} L{right:.1f},{base:.1f}")
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w:.1f}" '
            f'stroke-linecap="butt" stroke-linejoin="round"/>')


def sign_C(color: str) -> str:
    """C · Onde : une phrase qui monte puis redescend, un seul trait plein aux bouts ronds."""
    w = BODY * 0.10
    span = BODY * 0.62 - w              # longueur de l’axe, sans les bouts ronds
    amp = BODY * 0.165
    x0 = 512 - span / 2
    q = span / 4                         # un quart de période
    # Quart de sinusoïde en Bézier cubique (approximation classique de sin sur [0, π/2]) :
    # P1 = (0,5123 ; 0,5123), P2 = (1,0187 ; 1), P3 = (π/2 ; 1), remis à l’échelle q × amp.
    sx = q / (math.pi / 2)
    a1, a2 = 0.5122866 * sx, 1.0186954 * sx
    d = f"M{x0:.1f},512"
    for i in range(4):
        xa = x0 + i * q
        sign = -1 if i < 2 else 1        # la crête (vers le haut) puis le creux
        if i % 2 == 0:                   # de l’axe vers l’extremum
            c1 = (xa + a1, 512 + sign * 0.5122866 * amp)
            c2 = (xa + a2, 512 + sign * amp)
            end = (xa + q, 512 + sign * amp)
        else:                            # de l’extremum vers l’axe, symétrique
            c1 = (xa + q - a2, 512 + sign * amp)
            c2 = (xa + q - a1, 512 + sign * 0.5122866 * amp)
            end = (xa + q, 512)
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {end[0]:.1f},{end[1]:.1f}"
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w:.1f}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


# Tuile de chaque direction : dégradé vertical discret (haut plus clair), signe, et un filet de
# lumière d’un pixel sur le bord haut, comme les icônes du système.
DIRECTIONS = {
    "A": {"name": "Capitale", "top": "#2B2C32", "bottom": "#101114", "sign": sign_A, "ink": CHALK,
          "edge": "rgba(255,255,255,.10)"},
    "B": {"name": "Arches", "top": "#FFD65A", "bottom": "#FFB224", "sign": sign_B, "ink": GRAPHITE,
          "edge": "rgba(255,255,255,.35)"},
    "C": {"name": "Onde", "top": "#FFFFFF", "bottom": "#E6E4DE", "sign": sign_C, "ink": GRAPHITE,
          "edge": "rgba(255,255,255,.9)"},
}


def svg(body: str, size: int = CANVAS, defs: str = "") -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}">'
            f'{"<defs>" + defs + "</defs>" if defs else ""}{body}</svg>\n')


def grad(key: str, d: dict) -> str:
    return (f'<linearGradient id="g{key}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{d["top"]}"/><stop offset="1" stop-color="{d["bottom"]}"/></linearGradient>')


def macos(key: str, d: dict) -> str:
    """Icône macOS : corps de 824 dans la toile de 1 024, ombre portée, filet de lumière."""
    shape = squircle(INSET, INSET, BODY)
    defs = grad(key, d) + (
        '<filter id="sh" x="-10%" y="-10%" width="120%" height="125%">'
        '<feDropShadow dx="0" dy="12" stdDeviation="14" flood-color="#000" flood-opacity=".32"/></filter>'
        f'<clipPath id="c{key}"><path d="{shape}"/></clipPath>')
    edge = squircle(INSET + 1.5, INSET + 1.5, BODY - 3)
    body = (f'<path d="{shape}" fill="url(#g{key})" filter="url(#sh)"/>'
            f'<g clip-path="url(#c{key})"><path d="{edge}" fill="none" stroke="{d["edge"]}" stroke-width="3"/>'
            f'{d["sign"](d["ink"])}</g>')
    return svg(body, defs=defs)


def tile(key: str, d: dict) -> str:
    """Corps seul, sans marge ni ombre : la marque de la barre latérale, une favicon."""
    k = CANVAS / BODY
    defs = grad(key, d)
    shape = squircle(0, 0, CANVAS)
    inner = f'<g transform="translate(512 512) scale({k:.4f}) translate(-512 -512)">{d["sign"](d["ink"])}</g>'
    return svg(f'<path d="{shape}" fill="url(#g{key})"/>{inner}', defs=defs)


def ios(key: str, d: dict) -> str:
    """iPhone et PWA : carré plein, sans coins ; le système applique son masque."""
    k = CANVAS / BODY
    inner = f'<g transform="translate(512 512) scale({k:.4f}) translate(-512 -512)">{d["sign"](d["ink"])}</g>'
    return svg(f'<rect width="{CANVAS}" height="{CANVAS}" fill="url(#g{key})"/>{inner}', defs=grad(key, d))


def mono(key: str, d: dict, color: str = "#000") -> str:
    """Signe seul, une couleur, fond transparent (barre des menus, impression, gravure)."""
    k = CANVAS / BODY
    inner = f'<g transform="translate(512 512) scale({k:.4f}) translate(-512 -512)">{d["sign"](color)}</g>'
    return svg(inner)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for key, d in DIRECTIONS.items():
        (OUT / f"logo-{key}-macos.svg").write_text(macos(key, d))
        (OUT / f"logo-{key}-tuile.svg").write_text(tile(key, d))
        (OUT / f"logo-{key}-ios.svg").write_text(ios(key, d))
        (OUT / f"logo-{key}-mono.svg").write_text(mono(key, d))
    print("\n".join(sorted(p.name for p in OUT.glob("*.svg"))))


if __name__ == "__main__":
    main()
