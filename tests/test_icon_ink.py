"""Les barres du logo sont blanches, sur toutes les icônes servies et dans la marque de l’interface.

Jusqu’au 16 décembre 2026, elles étaient noires. Quand l’écran d’accueil d’iOS ou le Dock du Mac passent en
sombre, le système assombrit le fond de l’icône et garde la clarté du signe : des barres noires y deviennent
noires sur noir (mesuré : contraste 1,1:1). Aurélien a choisi l’option A (`docs/design/icone-sombre/`) :
barres blanches sur la tuile verte, qui restent blanches sur le fond assombri. Ce test lit les pixels des
PNG servis (le centre de la barre du milieu et la tuile au-dessus d’elle), les sources SVG, et la couleur
de la marque dans `melos.css`. Bibliothèque standard seulement : le décodeur PNG tient ici.
"""
from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
ICONS = STATIC / "icons"
MAKE = ROOT / "scripts" / "make_icons.py"
CSS = STATIC / "css" / "melos.css"

# (fichier, centre de la barre du milieu, point de la tuile au-dessus), en fraction du côté de l’image.
# Géométrie de make_icons.py : signe à 62 % (carré), 50 % (masquable), 60 % du corps de 824 posé à 100
# (Mac). La barre du milieu va de 52 à 82 dans la boîte de 100 du signe ; la tuile est prise au-dessus.
SQUARE = ((0.5, 0.665), (0.5, 0.40))
SERVED = [
    (STATIC / "apple-touch-icon.png", *SQUARE),
    (STATIC / "apple-touch-icon-precomposed.png", *SQUARE),
    (ICONS / "apple-touch-icon.png", *SQUARE),
    (ICONS / "icon-192.png", *SQUARE),
    (ICONS / "icon-512.png", *SQUARE),
    (ICONS / "icon-1024.png", *SQUARE),
    (ICONS / "icon-maskable-512.png", (0.5, 0.63), (0.5, 0.40)),
    (ICONS / "icon-macos-1024.png", (0.5, 643 / 1024), (0.5, 400 / 1024)),
]


def _png(path: Path) -> tuple[int, int, int, list[bytes]]:
    """Décode un PNG 8 bits RVB ou RVBA non entrelacé (ce que rend playwright) : largeur, hauteur, canaux, lignes."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} n’est pas un PNG"
    pos, idat, width = 8, b"", 0
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            assert depth == 8 and color in (2, 6) and interlace == 0, f"{path.name} : format PNG inattendu"
            channels = 3 if color == 2 else 4
        elif kind == b"IDAT":
            idat += chunk
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * channels
    rows, prev = [], bytes(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind, line = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up = prev[i]
            corner = prev[i - channels] if i >= channels else 0
            if kind == 1:
                line[i] = (line[i] + left) & 255
            elif kind == 2:
                line[i] = (line[i] + up) & 255
            elif kind == 3:
                line[i] = (line[i] + (left + up) // 2) & 255
            elif kind == 4:
                p = left + up - corner
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - corner)
                line[i] = (line[i] + (left if pa <= pb and pa <= pc else up if pb <= pc else corner)) & 255
        rows.append(bytes(line))
        prev = line
    return width, height, channels, rows


def _pixel(path: Path, fx: float, fy: float) -> tuple[int, int, int]:
    width, height, channels, rows = _png(path)
    x, y = int(width * fx), int(height * fy)
    row, i = rows[y], x * channels
    return row[i], row[i + 1], row[i + 2]


def _luminance(rgb: tuple[int, int, int]) -> float:
    def channel(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _hex(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


@pytest.mark.parametrize("path,bar,tile", SERVED, ids=lambda v: v.name if isinstance(v, Path) else "")
def test_served_icon_bars_are_white(path: Path, bar, tile):
    """Sur chaque PNG servi, la barre du milieu est blanche et la tuile autour reste verte."""
    bar_rgb, tile_rgb = _pixel(path, *bar), _pixel(path, *tile)
    assert _luminance(bar_rgb) > 0.85, f"{path.name} : barre {bar_rgb}, blanc attendu (les barres noires disparaissent en mode sombre)"
    assert tile_rgb[1] > 150 and tile_rgb[0] < 100 and tile_rgb[2] < 150, f"{path.name} : tuile {tile_rgb}, vert du logo attendu"


def test_icon_sources_draw_white_bars():
    """`INK` de make_icons.py est clair, et aucune source SVG ne garde l’ancien noir."""
    ink = re.search(r'^INK = "(#[0-9A-Fa-f]{6})"', MAKE.read_text(encoding="utf-8"), re.M)
    assert ink, "INK introuvable dans scripts/make_icons.py"
    assert _luminance(_hex(ink.group(1))) > 0.85, f"INK vaut {ink.group(1)} : barres blanches attendues"
    for svg in [ICONS / "icon.svg", *sorted((ICONS / "src").glob("*.svg"))]:
        fills = set(re.findall(r'<rect x="[^"]*" y="[^"]*" width="[^"]*" height="[^"]*" rx="[^"]*" fill="([^"]+)"',
                               svg.read_text(encoding="utf-8")))
        assert fills, f"{svg.name} : aucune barre trouvée"
        for fill in fills - {"currentColor"}:
            assert _luminance(_hex(fill)) > 0.85, f"{svg.name} : barres en {fill}, blanc attendu"


def test_interface_mark_matches_icon_ink():
    """La marque de l’interface (`.mark`) peint ses barres en `--logo-ink`, la même valeur que `INK`."""
    css = CSS.read_text(encoding="utf-8")
    token = re.search(r"--logo-ink:\s*(#[0-9A-Fa-f]{3,6})", css)
    assert token, "--logo-ink introuvable dans melos.css"
    ink = re.search(r'^INK = "(#[0-9A-Fa-f]{6})"', MAKE.read_text(encoding="utf-8"), re.M)
    assert ink, "INK introuvable dans scripts/make_icons.py"
    assert _hex(token.group(1)) == _hex(ink.group(1)), f"--logo-ink {token.group(1)} et INK {ink.group(1)} doivent aller ensemble"
    rule = re.search(r"^\.mark \{([^}]*)\}", css, re.M)
    assert rule and re.search(r"\bcolor:\s*var\(--logo-ink\)", rule.group(1)), ".mark doit prendre color: var(--logo-ink)"
