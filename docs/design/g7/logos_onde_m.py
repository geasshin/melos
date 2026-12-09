"""G7, temps 2 · trois tracés d’une onde qui se lit comme un M, en planches.

Rien de ce script ne sert l’application : il écrit `docs/design/g7/onde-m/planche.html` et les SVG des
trois logos. Bibliothèque standard seulement. La planche se capture avec playwright-cli (voir
`capture.js` à côté), puis le choix d’Aurélien s’applique aux icônes.

Chaque logo est une seule forme, une seule encre, sans dégradé ; une variante simplifiée sert sous 24 px
quand le détail s’y perd (trait plus épais, moins de barres).
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent / "onde-m"
GRAPHITE = "#141518"
CRAIE = "#F1F0EC"
SOLEIL = "#FFC83D"

# Tracés dans une boîte de 100 × 100, centrés, marges comprises.
LOGOS = {
    "A": {
        "nom": "Crêtes",
        "dit": "Un M dont les deux sommets sont des crêtes d’onde arrondies ; la pointe du milieu reste nette.",
        "trait": 11,
        "petit": 15,
        "d": "M18 80 L18 46 C18 16 47 16 50 52 C53 16 82 16 82 46 L82 80",
    },
    "B": {
        "nom": "Houle",
        "dit": "Le même M entièrement lisse : le creux du milieu est une vague, aucune pointe.",
        "trait": 11,
        "petit": 15,
        "d": "M17 80 L17 46 C17 17 41 17 43 41 C44 55 56 55 57 41 C59 17 83 17 83 46 L83 80",
    },
    "C": {
        "nom": "Égaliseur",
        "dit": "Des barres de niveau sonore, posées sur une même ligne, dont les sommets dessinent le M.",
        "barres": [(20, 18), (35, 34), (50, 52), (65, 34), (80, 18)],
        "large": 10,
        "petit_barres": [(24, 20), (50, 50), (76, 20)],
        "petit_large": 16,
    },
}


def glyph(key: str, ink: str, small: bool = False) -> str:
    """Le signe seul, en SVG, dans une boîte de 100."""
    logo = LOGOS[key]
    if "d" in logo:
        w = logo["petit"] if small else logo["trait"]
        return (f'<path d="{logo["d"]}" fill="none" stroke="{ink}" stroke-width="{w}" '
                'stroke-linecap="round" stroke-linejoin="round"/>')
    bars = logo["petit_barres"] if small else logo["barres"]
    width = logo["petit_large"] if small else logo["large"]
    return "".join(
        f'<rect x="{x - width / 2}" y="{top}" width="{width}" height="{82 - top}" rx="{width / 2}" fill="{ink}"/>'
        for x, top in bars)


def tile(key: str, bg: str, ink: str, size: int, small: bool | None = None, radius: float = 22.5) -> str:
    """Une tuile carrée arrondie (le corps d’une icône) avec le signe à 62 % de son côté."""
    small = size <= 24 if small is None else small
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 100 100">'
            f'<rect width="100" height="100" rx="{radius}" fill="{bg}"/>'
            f'<g transform="translate(19 19) scale(.62)">{glyph(key, ink, small)}</g></svg>')


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fonds = [("craie", CRAIE, GRAPHITE), ("graphite", GRAPHITE, CRAIE), ("soleil", SOLEIL, GRAPHITE)]
    for key in LOGOS:
        for nom, bg, ink in fonds:
            (OUT / f"logo-{key}-{nom}.svg").write_text(tile(key, bg, ink, 1024), encoding="utf-8")
        (OUT / f"logo-{key}-signe.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{glyph(key, "currentColor")}</svg>',
            encoding="utf-8")

    rows = []
    for key, logo in LOGOS.items():
        cells = []
        for nom, bg, ink in fonds:
            sizes = "".join(f'<div class="sz">{tile(key, bg, ink, s)}<small>{s}</small></div>' for s in (256, 128, 64, 32, 16))
            cells.append(f'<div class="fond"><h3>{nom}</h3><div class="sizes">{sizes}</div>'
                         f'<div class="zoom" data-svg="{tile(key, bg, ink, 16).replace(chr(34), "&quot;")}"></div></div>')
        tabs = "".join(
            f'<div class="tab{" on" if i == 0 else ""}">{tile(key, SOLEIL, GRAPHITE, 16) if i == 0 else "<i></i>"}'
            f'<span>{"Melos" if i == 0 else t}</span></div>'
            for i, t in enumerate(["Melos", "Boîte de réception", "Documents", "Météo"]))
        side = (f'<div class="side"><div class="wm">{tile(key, GRAPHITE, SOLEIL, 30, small=False, radius=26)}'
                f'<b>MELOS</b></div><div class="wm light">{tile(key, SOLEIL, GRAPHITE, 30, small=False, radius=26)}<b>MELOS</b></div></div>')
        rows.append(f'<section><h2>{key} · {logo["nom"]}</h2><p>{logo["dit"]}</p><div class="fonds">{"".join(cells)}</div>'
                    f'<div class="ctx"><div class="tabs">{tabs}</div>{side}</div></section>')

    html = f"""<!doctype html><html lang="fr"><meta charset="utf-8"><title>Melos · onde en M</title>
<style>
body {{ margin: 0; padding: 32px 40px; background: #0f1012; color: #f1f0ec; font: 14px/1.4 -apple-system, system-ui, sans-serif; }}
h1 {{ font: 800 30px/1 'Helvetica Neue', sans-serif; text-transform: uppercase; letter-spacing: .02em; margin: 0 0 6px; }}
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
.wm b {{ font: 900 24px/1 'Helvetica Neue', sans-serif; letter-spacing: .01em; }}
</style>
<h1>Melos · une onde qui se lit comme un M</h1>
<p>Trois tracés, une seule encre, sans dégradé. Sur craie, graphite et soleil ; à 256, 128, 64, 32 et 16 px (vraie taille),
16 px grossi au pixel ; dans un onglet de navigateur et à côté du mot Melos dans la barre latérale.</p>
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
