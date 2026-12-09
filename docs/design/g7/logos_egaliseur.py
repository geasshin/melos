"""G7, temps 3 · trois logos « égaliseur qui forme un M », en planches.

Aurélien a retenu l’idée de l’égaliseur (C du 9 décembre) et demande trois réalisations, dont une où l’on
voit le M lui-même : la jambe gauche droite, le triangle inversé du milieu, et les barres d’égaliseur qui
descendent à l’intérieur. Rien de ce script ne sert l’application : il écrit `docs/design/g7/egaliseur/`.
Bibliothèque standard seulement.

Chaque signe tient dans une boîte de 100, une seule encre, sans dégradé ; une version simplifiée sert sous
24 px quand le détail s’y perd.
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent / "egaliseur"
GRAPHITE = "#141518"
CRAIE = "#F1F0EC"
SOLEIL = "#FFC83D"
TOP, BASE = 18, 82          # haut et pied du signe


def bar(x: float, y0: float, y1: float, w: float, ink: str) -> str:
    """Une barre verticale aux bouts ronds, de y0 à y1."""
    return f'<rect x="{x - w / 2:.2f}" y="{y0:.2f}" width="{w:.2f}" height="{y1 - y0:.2f}" rx="{w / 2:.2f}" fill="{ink}"/>'


def v_at(x: float) -> float:
    """La ligne du V du M : des coins hauts (18, 18) et (82, 18) au creux (50, 58)."""
    return TOP + (58 - TOP) * (1 - abs(x - 50) / 32)


def suspendu(ink: str, small: bool) -> str:
    """D : deux jambes pleines ; entre elles, des barres pendues au haut, dont les pieds tracent le V."""
    if small:
        return bar(22, TOP, BASE, 14, ink) + bar(78, TOP, BASE, 14, ink) + bar(50, TOP, 60, 14, ink)
    out = bar(20, TOP, BASE, 11, ink) + bar(80, TOP, BASE, 11, ink)
    for x in (35, 50, 65):
        out += bar(x, TOP, v_at(x) + 4, 9, ink)
    return out


def contour(ink: str, small: bool) -> str:
    """E : le M d’un seul trait ; sous le V, des barres de niveau qui montent jusqu’au trait."""
    w = 13 if small else 8
    m = (f'<path d="M18 {BASE} L18 {TOP} L50 58 L82 {TOP} L82 {BASE}" fill="none" stroke="{ink}" '
         f'stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>')
    if small:
        return m + bar(50, 70, BASE, 10, ink)
    return m + "".join(bar(x, v_at(x) + 12, BASE, 5.5, ink) for x in (32, 41, 50, 59, 68))


def escalier(ink: str, small: bool) -> str:
    """F : des barres posées sur une ligne ; les deux du bord pleine hauteur et plus larges, les autres
    descendent en marches jusqu’au centre, et leurs sommets dessinent le M."""
    if small:
        return (bar(20, TOP, BASE, 13, ink) + bar(50, 52, BASE, 13, ink) + bar(80, TOP, BASE, 13, ink)
                + bar(35, 36, BASE, 9, ink) + bar(65, 36, BASE, 9, ink))
    out = bar(18, TOP, BASE, 10, ink) + bar(82, TOP, BASE, 10, ink)
    for x in (30, 40, 50, 60, 70):
        out += bar(x, v_at(x), BASE, 6.5, ink)
    return out


LOGOS = {
    "D": ("Suspendu", "Les jambes du M sont deux barres pleines ; entre elles, trois barres pendent du haut, "
          "de plus en plus longues vers le centre : leurs pieds dessinent le triangle inversé du M.", suspendu),
    "E": ("Contour", "Le M d’un seul trait, et dans le creux sous le V, des barres de niveau qui montent "
          "jusqu’au trait.", contour),
    "F": ("Escalier", "Sept barres posées sur une ligne ; celles du bord pleine hauteur et plus larges, les "
          "autres descendent en marches jusqu’au centre : leurs sommets sont le M.", escalier),
}


def tile(key: str, bg: str, ink: str, size: int, small: bool | None = None, radius: float = 22.5) -> str:
    small = size <= 24 if small is None else small
    glyph = LOGOS[key][2](ink, small)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 100 100">'
            f'<rect width="100" height="100" rx="{radius}" fill="{bg}"/>'
            f'<g transform="translate(19 19) scale(.62)">{glyph}</g></svg>')


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fonds = [("craie", CRAIE, GRAPHITE), ("graphite", GRAPHITE, CRAIE), ("soleil", SOLEIL, GRAPHITE)]
    for key in LOGOS:
        for nom, bg, ink in fonds:
            (OUT / f"logo-{key}-{nom}.svg").write_text(tile(key, bg, ink, 1024), encoding="utf-8")
    rows = []
    for key, (nom_logo, dit, _) in LOGOS.items():
        cells = []
        for nom, bg, ink in fonds:
            sizes = "".join(f'<div class="sz">{tile(key, bg, ink, s)}<small>{s}</small></div>' for s in (256, 128, 64, 32, 16))
            cells.append(f'<div class="fond"><h3>{nom}</h3><div class="sizes">{sizes}</div>'
                         f'<div class="zoom" data-svg="{tile(key, bg, ink, 16).replace(chr(34), "&quot;")}"></div></div>')
        tabs = "".join(
            f'<div class="tab{" on" if i == 0 else ""}">{tile(key, SOLEIL, GRAPHITE, 16) if i == 0 else "<i></i>"}'
            f'<span>{t}</span></div>' for i, t in enumerate(["Melos", "Boîte de réception", "Documents", "Météo"]))
        side = (f'<div class="side"><div class="wm">{tile(key, GRAPHITE, SOLEIL, 30, small=False, radius=26)}'
                f'<b>MELOS</b></div><div class="wm">{tile(key, SOLEIL, GRAPHITE, 30, small=False, radius=26)}<b>MELOS</b></div></div>')
        rows.append(f'<section><h2>{key} · {nom_logo}</h2><p>{dit}</p><div class="fonds">{"".join(cells)}</div>'
                    f'<div class="ctx"><div class="tabs">{tabs}</div>{side}</div></section>')
    html = f"""<!doctype html><html lang="fr"><meta charset="utf-8"><title>Melos · égaliseur en M</title>
<style>
body {{ margin: 0; padding: 32px 40px; background: #0f1012; color: #f1f0ec; font: 14px/1.4 -apple-system, system-ui, sans-serif; }}
h1 {{ font: 800 30px/1 'Helvetica Neue', sans-serif; text-transform: uppercase; margin: 0 0 6px; }}
section {{ border-top: 1px solid #2a2b30; padding: 26px 0 30px; }}
h2 {{ font: 800 22px/1 'Helvetica Neue', sans-serif; text-transform: uppercase; margin: 0 0 6px; }}
p {{ margin: 0 0 18px; color: #a6a7ae; }}
.fonds {{ display: flex; gap: 28px; }}
.fond h3 {{ margin: 0 0 8px; font-size: 12px; color: #85868e; font-weight: 600; text-transform: uppercase; letter-spacing: .08em; }}
.sizes {{ display: flex; align-items: flex-end; gap: 12px; }}
.sz {{ display: grid; justify-items: center; gap: 4px; }} .sz small {{ color: #85868e; font-size: 11px; }}
.zoom {{ margin-top: 10px; display: flex; align-items: center; gap: 8px; color: #85868e; font-size: 11px; }}
.zoom canvas {{ width: 96px; height: 96px; image-rendering: pixelated; border-radius: 4px; }}
.ctx {{ display: flex; gap: 28px; margin-top: 20px; align-items: center; }}
.tabs {{ display: flex; background: #dedcd6; padding: 6px 6px 0; border-radius: 10px 10px 0 0; gap: 2px; }}
.tab {{ display: flex; align-items: center; gap: 7px; padding: 7px 12px; border-radius: 8px 8px 0 0; color: #3a3a3a; font-size: 12px; width: 140px; }}
.tab.on {{ background: #f6f5f1; }} .tab i {{ width: 16px; height: 16px; border-radius: 3px; background: #b9b7b0; }}
.side {{ display: flex; gap: 14px; }}
.wm {{ display: flex; align-items: center; gap: 10px; background: #17181b; padding: 12px 16px; border-radius: 10px; }}
.wm b {{ font: 900 24px/1 'Helvetica Neue', sans-serif; }}
</style>
<h1>Melos · l’égaliseur qui forme un M</h1>
<p>Trois réalisations, une seule encre, sans dégradé. Craie, graphite, soleil ; 256 à 16 px (vraie taille) et 16 px
grossi au pixel ; dans un onglet de navigateur et à côté du mot Melos.</p>
{"".join(rows)}
<script>
for (const z of document.querySelectorAll('.zoom')) {{
  const img = new Image();
  img.onload = () => {{ const c = document.createElement('canvas'); c.width = 16; c.height = 16; c.getContext('2d').drawImage(img, 0, 0, 16, 16); z.append(c, '16 px grossi'); }};
  img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(z.dataset.svg);
}}
</script></html>"""
    (OUT / "planche.html").write_text(html, encoding="utf-8")
    print("écrit :", OUT / "planche.html")


if __name__ == "__main__":
    main()
