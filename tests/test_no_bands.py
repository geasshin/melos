"""Le motif à trois bandes a quitté l’interface (G7, décision du 9 décembre 2026) : ni composant, ni classe,
ni règle de style ne le ramène. Les encres restent (jaquettes de mix, pochettes de remplacement), le motif non."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"


def _sources(suffix: str) -> dict[str, str]:
    return {str(p.relative_to(STATIC)): p.read_text(encoding="utf-8") for p in STATIC.rglob(f"*{suffix}")
            if "vendor" not in p.parts}


def test_no_view_draws_the_three_band_motif():
    found = {name: m for name, text in _sources(".js").items()
             for m in re.findall(r"<\$\{Band(?:Chip)?\}|class=\"band(?:-chip|-run)?\b|\bexport function Band(?:Chip)?\b", text)}
    assert not found, f"le motif des bandes revient : {found}"


def test_no_stylesheet_styles_the_band_motif():
    found = {name: m for name, text in _sources(".css").items()
             for m in re.findall(r"\.band(?:-chip|-run)?\b[^{]*\{", text)}
    assert not found, f"une règle de style peint encore les bandes : {found}"


def test_a_mix_jacket_draws_its_shapes_from_the_mix_id():
    ui = (STATIC / "js" / "ui.js").read_text(encoding="utf-8")
    assert "<${MixArt} seed=${mix.id} named=${!n} />" in ui, "la carte de mix ne passe plus par MixArt avec l’identifiant du mix"
    mix = (STATIC / "js" / "views" / "mix.js").read_text(encoding="utf-8")
    assert "<${MixArt} seed=${mix.id} named=${!daily} />" in mix, "l’en-tête du mix ne passe plus par MixArt avec l’identifiant du mix"
