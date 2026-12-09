"""Garde de contraste (G1) : les couples texte/fond de l’interface, mesurés sur les jetons réels.

Aucune couleur n’est recopiée ici : les jetons viennent du bloc `:root` de `static/css/melos.css`,
et les six encres de la jaquette des mix viennent de `static/js/fmt.js`, avec la règle de texte
clair que ce fichier applique (`LIGHT_TEXT`). Un jeton renommé, une encre changée, un couple qui
passe sous son seuil font échouer ce fichier, en nommant le couple, les deux couleurs et le
rapport mesuré.

Ce test garde une règle, il ne juge pas un goût : un couple sous son seuil se déclare dans
`KNOWN_LOW` avec son rapport mesuré et sa raison, et une entrée de `KNOWN_LOW` qui repasse
au-dessus du seuil fait échouer la suite (la liste se nettoie, elle ne s’empile pas).

Seuils WCAG 2.1 : 4,5 pour du texte courant, 3 pour du grand texte (24 px, ou 18,66 px en gras)
et pour un indicateur d’interface, ici l’anneau de focus.

Ce qui n’est pas mesurable ici est dit dans `docs/design-pass.md`, section du 7 décembre 2026 :
dégradés, images derrière du texte, `color-mix`, `backdrop-filter`, états désactivés par opacité.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = ROOT / "static" / "css" / "melos.css"
FMT = ROOT / "static" / "js" / "fmt.js"

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


# ---------------------------------------------------------------- lecture des jetons

def _root_block(text: str) -> str:
    """Le contenu du premier bloc `:root` (celui des jetons), accolades imbriquées comprises."""
    start = text.index(":root")
    open_brace = text.index("{", start)
    depth = 0
    for i in range(open_brace, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace + 1:i]
    raise AssertionError("bloc :root non refermé dans static/css/melos.css")


def _tokens() -> dict[str, str]:
    """Les couleurs déclarées dans `:root`, alias `var(--…)` résolus."""
    block = _root_block(CSS.read_text(encoding="utf-8"))
    raw = {m.group(1): m.group(2).strip() for m in re.finditer(r"--([\w-]+)\s*:\s*([^;]+);", block)}

    def resolve(name: str, depth: int = 0) -> str:
        if name not in raw:
            raise AssertionError(
                f"le jeton --{name} n’existe plus dans le bloc :root de static/css/melos.css : "
                "le couple qui s’y appuie doit être mis à jour, pas la couleur inventée"
            )
        value = raw[name]
        alias = re.fullmatch(r"var\(--([\w-]+)\)", value)
        if alias and depth < 8:
            return resolve(alias.group(1), depth + 1)
        return value

    colors = {}
    for name in raw:
        value = resolve(name)
        if HEX.match(value):
            colors[name] = value.lower()
    return colors


def _band_inks() -> tuple[list[str], set[str]]:
    """Les encres de `bandFor()` et celles qui reçoivent du texte clair (`LIGHT_TEXT`)."""
    source = FMT.read_text(encoding="utf-8")
    inks = re.search(r"export const INKS = \[([^\]]+)\]", source)
    light = re.search(r"const LIGHT_TEXT = new Set\(\[([^\]]*)\]\)", source)
    if not inks or not light:
        raise AssertionError("INKS ou LIGHT_TEXT introuvable dans static/js/fmt.js")
    return (
        [h.lower() for h in re.findall(r"'(#[0-9a-fA-F]{6})'", inks.group(1))],
        {h.lower() for h in re.findall(r"'(#[0-9a-fA-F]{6})'", light.group(1))},
    )


# Les six jetons d’encre, dans l’ordre de `bandFor()` : un mix les parcourt par sa teinte.
INK_TOKENS = ("vermillon", "soleil", "cobalt", "menthe", "fuchsia", "glacier")


# ---------------------------------------------------------------- calcul WCAG

def _rgb(value: str) -> tuple:
    value = value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def _hex(rgb: tuple) -> str:
    return "#%02x%02x%02x" % rgb


def _luminance(rgb: tuple) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float:
    """Rapport de contraste WCAG 2.1 entre deux couleurs opaques en hexadécimal."""
    hi, lo = sorted((_luminance(_rgb(fg)), _luminance(_rgb(bg))), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _over(fg: tuple, bg: tuple, alpha: float) -> tuple:
    """Une couleur posée à `alpha` sur `bg`, composée en sRGB comme le fait le navigateur."""
    return tuple(round(alpha * f + (1 - alpha) * b) for f, b in zip(fg, bg))


# ---------------------------------------------------------------- couples employés

# Chaque entrée : les deux jetons, le seuil qui s’y applique, et la preuve dans le CSS.
# `alpha` compose le texte sur son fond (opacité du texte) ; `bg_alpha` compose le fond sur `base`.
COUPLES: list[dict] = [
    # Fond de page, fond des barres, surfaces de carte
    dict(key="ink/bg", fg="ink", bg="bg", min=4.5, where="body (melos.css:73)"),
    dict(key="ink-2/bg", fg="ink-2", bg="bg", min=4.5, where=".muted, .trow .s, .empty p (melos.css:87, 256, 383)"),
    dict(key="ink-3/bg", fg="ink-3", bg="bg", min=4.5, where=".tab, .lyr-line (melos.css:113, 736)"),
    dict(key="ink/bg-2", fg="ink", bg="bg-2", min=4.5, where=".bar .now .t (melos.css:585)"),
    dict(key="ink-2/bg-2", fg="ink-2", bg="bg-2", min=4.5, where=".nav-item, .bar .now .s (melos.css:561, 587)"),
    dict(key="ink/surface", fg="ink", bg="surface", min=4.5, where=".li .t, .dz-row .t, .trow:hover (melos.css:499, 852, 270)"),
    dict(key="ink-2/surface", fg="ink-2", bg="surface", min=4.5, where=".li .s, .best .s, .chip-btn (melos.css:500, 304, 200)"),
    dict(key="ink-3/surface", fg="ink-3", bg="surface", min=4.5, where=".trow.missing .idx, .trow .end .heart (melos.css:838, 840)"),
    dict(key="ink/raised", fg="ink", bg="raised", min=4.5, where=".btn-ghost, .sheet, .menu button (melos.css:151, 462, 480)"),
    dict(key="ink-2/raised", fg="ink-2", bg="raised", min=4.5, where=".tag, .sheet .body p, .days (melos.css:285, 472, 549)"),
    dict(key="ink-3/raised", fg="ink-3", bg="raised", min=4.5, where=".field span, .pick-round (melos.css:760, 772)"),
    dict(key="ink/raised-2", fg="ink", bg="raised-2", min=4.5, where=".pick.on, .icon-btn.add-one (melos.css:752, 806)"),
    dict(key="ink/mini", fg="ink", bg="#232428", min=4.5, where=".mini .t (melos.css:400, 403) : le fond du mini-lecteur, hors jetons"),
    dict(key="ink-2/mini", fg="ink-2", bg="#232428", min=4.5, where=".mini .s (melos.css:404)"),
    # Encres de rôle portées par du texte (actualité, danger, like, mise à jour)
    dict(key="active/bg", fg="active", bg="bg", min=4.5, where=".trow.playing .t, .qitem.playing .t (melos.css:261, 351)"),
    dict(key="active/surface", fg="active", bg="surface", min=4.5, where="rangée en lecture survolée (melos.css:261 + 270)"),
    dict(key="danger/bg", fg="danger", bg="bg", min=4.5, where=".btn-danger sur une page (melos.css:152)"),
    dict(key="danger/raised", fg="danger", bg="raised", min=4.5, where=".btn-danger dans une feuille (sheets.js:295, 309, 320)"),
    dict(key="new/bg", fg="new", bg="bg", min=4.5, where=".add-banner .count, .trow .s .ok (melos.css:809, 257)"),
    dict(key="like/bg", fg="like", bg="bg", min=4.5, where=".icon-btn.liked, .trow .end .heart.liked (melos.css:167, 841)"),
    dict(key="soleil/raised", fg="soleil", bg="raised", min=4.5, where=".update-box a (melos.css:504, 506)"),
    dict(key="new/tag", fg="new", bg="new", bg_alpha=0.1, base="bg", min=4.5, where=".tag.good (melos.css:286)"),
    dict(key="danger/tag", fg="danger", bg="danger", bg_alpha=0.1, base="bg", min=4.5, where=".tag.bad (melos.css:288)"),
    dict(key="like/days", fg="like", bg="like", bg_alpha=0.1, base="bg", min=4.5, where=".days.kept (melos.css:551)"),
    # Texte sombre sur craie, sur soleil et sur menthe
    dict(key="ink-inv/ink", fg="ink-inv", bg="ink", min=4.5, where=".btn-primary, .play-btn, .toast (melos.css:149, 170, 489)"),
    dict(key="ink-inv/soleil", fg="ink-inv", bg="soleil", min=4.5, where=".dot, .nav-item .count (melos.css:116, 565)"),
    dict(key="ink-inv/menthe", fg="ink-inv", bg="menthe", min=4.5, where=".icon-btn.add-one.done (melos.css:808)"),
    dict(key="toast-error", fg="#ffd9d1", bg="#3a1712", min=4.5, where=".toast.error (melos.css:491) : couple écrit en dur, hors jetons"),
    # Anneau de focus (indicateur d’interface, seuil 3)
    dict(key="focus/bg", fg="focus", bg="bg", min=3.0, where=":focus-visible (melos.css:84)"),
    dict(key="focus/surface", fg="focus", bg="surface", min=3.0, where="rangée survolée au clavier (melos.css:84, 270)"),
    dict(key="focus/raised", fg="focus", bg="raised", min=3.0, where="feuille au clavier (melos.css:84, 462)"),
    # Titre masqué : une seule encre sourde, jamais une opacité posée sur une autre encre (la classe
    # `muted` de la 0.4.11 percutait l’utilitaire `.muted` et donnait 2,52:1, mesuré le 9 décembre).
    dict(key="ink-3/surface muted", fg="ink-3", bg="surface", min=4.5,
         where=".trow.is-muted .txt .t (melos.css:989)"),
]


def _jackets() -> dict[str, str]:
    """Le fond de jaquette de chaque encre (`JACKET` de fmt.js) : le texte y est toujours la craie."""
    source = FMT.read_text(encoding="utf-8")
    found = re.search(r"export const JACKET = \{([^}]+)\}", source)
    if not found:
        raise AssertionError("JACKET introuvable dans static/js/fmt.js")
    return {k.lower(): v.lower() for k, v in re.findall(r"'(#[0-9a-fA-F]{6})': '(#[0-9a-fA-F]{6})'", found.group(1))}


def _band_couples() -> list[dict]:
    """La jaquette des mix : la craie sur le fond de jaquette de chaque encre, au seuil du grand texte.

    Décision d’Aurélien du 9 décembre 2026 : tout le texte d’une jaquette est blanc. Le numéro (72 px et
    plus) et le nom (19 px gras et plus) sont du grand texte, d’où 3:1 ; le petit « Mix » de 12 px est à
    pleine opacité et reste sous le seuil strict du petit texte, choix assumé pour garder les couleurs vives.
    """
    jackets = _jackets()
    tokens = _tokens()
    out = []
    for token in INK_TOKENS:
        ink = tokens[token]
        out.append(dict(
            key=f"jaquette:{token}", fg=tokens["ink"], bg=jackets[ink], min=3.0,
            where=f"numéro et nom d’un mix sur le fond de jaquette de --{token} (fmt.js, JACKET)",
        ))
    return out


def all_couples() -> list[dict]:
    return COUPLES + _band_couples()


def compose(couple: dict, tokens: dict[str, str]) -> tuple[str, str]:
    """Les deux couleurs effectives d’un couple : opacité du texte et fond translucide composés."""
    fg = tokens.get(couple["fg"], couple["fg"])
    bg = tokens.get(couple["bg"], couple["bg"])
    if couple.get("bg_alpha") is not None:
        bg = _hex(_over(_rgb(bg), _rgb(tokens[couple["base"]]), couple["bg_alpha"]))
    if couple.get("alpha") is not None:
        fg = _hex(_over(_rgb(fg), _rgb(bg), couple["alpha"]))
    return fg, bg


def measure(couple: dict, tokens: dict[str, str]) -> float:
    return contrast(*compose(couple, tokens))


# ---------------------------------------------------------------- couples déclarés bas

# Un couple sous son seuil, son rapport mesuré tel quel, et la raison. Une entrée qui repasse
# au-dessus du seuil fait échouer `test_known_low_is_up_to_date` : on la retire, on ne la laisse pas.
KNOWN_LOW: dict[str, dict] = {
    "ink-3/raised": dict(
        ratio=4.49,
        reason=(
            "Étiquettes de champ (11 px, capitales) et nom d’artiste d’une pastille de mix, "
            "sur le fond de feuille : 0,01 sous le seuil. Gardé tel quel (Aurélien, 7 décembre) : "
            "l’écart n’est pas perceptible et assombrir --raised ou éclaircir --ink-3 changerait "
            "deux fonds pour un centième."
        ),
    ),
}


# ---------------------------------------------------------------- tests

def test_color_tokens_exist():
    """Chaque couple s’appuie sur un jeton (ou une valeur) réellement résoluble."""
    tokens = _tokens()
    unknown = sorted({
        value
        for couple in all_couples()
        for value in (couple.get("fg"), couple.get("bg"), couple.get("base"))
        if isinstance(value, str) and not HEX.match(value) and value not in tokens
    })
    assert not unknown, (
        "jetons de couleur absents du bloc :root de static/css/melos.css : " + ", ".join(unknown)
    )


def test_band_inks_are_tokens():
    """Les six encres de `fmt.js` sont les six jetons de bande : une valeur ne peut pas dériver."""
    inks, _ = _band_inks()
    tokens = _tokens()
    ink_tokens = {tokens[name] for name in INK_TOKENS}
    assert len(inks) == len(INK_TOKENS), f"{len(inks)} encres dans fmt.js, {len(INK_TOKENS)} attendues"
    orphans = [ink for ink in inks if ink not in ink_tokens]
    assert not orphans, (
        "encres de fmt.js qui n’ont pas de jeton de bande dans static/css/melos.css : "
        + ", ".join(orphans)
        + " (la jaquette et les bandes ne peignent plus la même couleur)"
    )


def test_couples_meet_their_threshold():
    """Un couple sous son seuil doit être déclaré dans KNOWN_LOW, avec sa raison."""
    tokens = _tokens()
    failures = []
    for couple in all_couples():
        ratio = measure(couple, tokens)
        if ratio >= couple["min"]:
            continue
        if couple["key"] in KNOWN_LOW:
            continue
        fg, bg = compose(couple, tokens)
        failures.append(
            f"  {couple['key']} : {fg} sur {bg} = {ratio:.2f}:1, seuil {couple['min']}:1 "
            f"({couple['where']})"
        )
    assert not failures, (
        "couples sous leur seuil de contraste, sans déclaration dans KNOWN_LOW :\n"
        + "\n".join(failures)
        + "\nDéclare-les dans KNOWN_LOW avec leur rapport mesuré et la raison, "
        "ou corrige la couleur dans static/css/melos.css."
    )


def test_known_low_is_up_to_date():
    """Une entrée de KNOWN_LOW qui repasse au-dessus du seuil, ou qui ment sur son rapport, échoue."""
    tokens = _tokens()
    couples = {c["key"]: c for c in all_couples()}
    orphans = sorted(set(KNOWN_LOW) - set(couples))
    assert not orphans, "entrées de KNOWN_LOW sans couple correspondant : " + ", ".join(orphans)

    stale, drifted = [], []
    for key, entry in KNOWN_LOW.items():
        couple = couples[key]
        ratio = measure(couple, tokens)
        if ratio >= couple["min"]:
            stale.append(f"  {key} : {ratio:.2f}:1, au-dessus du seuil {couple['min']}:1, à retirer de KNOWN_LOW")
        elif abs(ratio - entry["ratio"]) > 0.05:
            drifted.append(
                f"  {key} : {ratio:.2f}:1 mesuré, {entry['ratio']}:1 déclaré, mets le rapport à jour"
            )
    assert not stale and not drifted, "\n".join(
        (["entrées de KNOWN_LOW devenues inutiles :"] if stale else [])
        + stale
        + (["rapports déclarés qui ne correspondent plus :"] if drifted else [])
        + drifted
    )


def test_every_ink_has_its_jacket():
    """Chaque encre a son fond de jaquette, de la même famille de teinte que l’encre (pas un gris)."""
    inks, _ = _band_inks()
    jackets = _jackets()
    assert sorted(jackets) == sorted(inks), "JACKET doit couvrir exactement les six encres"
    for ink, jacket in jackets.items():
        r, g, b = (int(jacket[i:i + 2], 16) for i in (1, 3, 5))
        assert max(r, g, b) - min(r, g, b) >= 90, f"{jacket}, fond de {ink}, a perdu sa couleur"

if __name__ == "__main__":  # lecture rapide du tableau sans pytest
    tokens = _tokens()
    for couple in all_couples():
        fg, bg = compose(couple, tokens)
        print(f"{couple['key']:22s} {fg} sur {bg} {contrast(fg, bg):6.2f}  seuil {couple['min']}")


def test_a_muted_row_does_not_stack_an_opacity_on_its_ink():
    """Le titre masqué s’éteint par une encre (ink-3), pas par une opacité : deux réglages empilés
    l’avaient rendu plus pâle qu’un titre absent de la bibliothèque. La classe porte `is-muted` pour ne
    pas ramasser l’utilitaire `.muted`."""
    css = CSS.read_text(encoding="utf-8")
    assert ".trow.is-muted" in css
    assert ".trow.muted" not in css
    rules = [line for line in css.splitlines() if ".trow.is-muted" in line and "{" in line]
    assert rules, "les règles du titre masqué ont disparu"
    for rule in rules:
        selector, body = rule.split("{", 1)
        if "opacity" not in body:
            continue
        # Seule la pochette (une image, sans encre) peut s’atténuer : jamais le texte.
        assert selector.strip().endswith(".art"), rule

