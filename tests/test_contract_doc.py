"""Comparaison mécanique de `docs/contrat.md` avec le routeur.

Le contrat est la promesse faite au client ; le routeur est ce que le serveur publie. Ce fichier
lit les deux et refuse l'écart dans les deux sens :

- chaque chemin cité dans un bloc de code du contrat (`GET /api/...`, `POST /api/...`) doit
  exister dans le routeur, avec la même méthode : une ligne de contrat qui ne correspond à rien
  est une promesse morte ;
- chaque route du routeur doit être citée dans le contrat : une route que le contrat ignore
  n'est pas tenue par écrit, donc pas vérifiable.

Tolérances, explicites et motivées :

- la requête (`?q=…`, `?artist=…`) ne fait pas partie du chemin ;
- les noms de paramètres sont ignorés (`<id>`, `<int:track_id>`, `<nom>` valent tous `{}`) ;
- une ligne `GET/PATCH /api/settings` vaut pour les deux méthodes ;
- deux adresses sont citées comme formes d'URL et non comme routes, et sont donc dispensées :
  voir `TOLERATED_UNCITED`.

Quand ce test échoue, il nomme les chemins : c'est le contrat qui doit être mis à jour (par qui
tient `docs/`), pas le test qu'on assouplit.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import melos.routes  # noqa: F401  (importer enregistre toutes les routes sur le routeur)
from melos.http import router

CONTRACT = Path(__file__).resolve().parent.parent / "docs" / "contrat.md"

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
METHOD_TOKEN = r"(?:" + "|".join(METHODS) + r")"
# `GET`, ou `GET/PATCH`, en tête de ligne, suivi d'un chemin qui commence par /.
ROUTE_LINE = re.compile(rf"^\s*({METHOD_TOKEN}(?:/{METHOD_TOKEN})*)\s+(/\S*)")
CODE_BLOCK = re.compile(r"```[A-Za-z]*\n(.*?)```", re.S)
PLACEHOLDER = re.compile(r"<[^>]*>|\{[^{}]*\}")

# Un chemin que le contrat ne cite jamais, et pourquoi c'est acceptable.
TOLERATED_UNCITED = {
    ("GET", "/api/image"): "cité comme forme d'adresse (/api/image?u=…), jamais comme route",
    ("GET", "/media/covers/{}"): "cité comme dossier des pochettes, jamais comme route",
}


def _norm(path: str) -> str:
    """Chemin comparable : sans requête, sans ponctuation de phrase, paramètres confondus."""
    path = path.split("?")[0]
    path = path.split("#")[0]
    path = path.rstrip(".,;:)»`")
    return PLACEHOLDER.sub("{}", path)


def _cited() -> set[tuple[str, str]]:
    """(méthode, chemin normalisé) de chaque ligne de route des blocs de code du contrat."""
    text = CONTRACT.read_text(encoding="utf-8")
    cited: set[tuple[str, str]] = set()
    for block in CODE_BLOCK.findall(text):
        for line in block.splitlines():
            match = ROUTE_LINE.match(line)
            if not match:
                continue
            for method in match.group(1).split("/"):
                cited.add((method, _norm(match.group(2))))
    return cited


def _published() -> set[tuple[str, str]]:
    """(méthode, chemin normalisé) de chaque route enregistrée sur le routeur."""
    return {(method, _norm(route.pattern)) for route in router.routes for method in route.methods}


CITED = _cited()
PUBLISHED = _published()


def test_the_contract_is_readable():
    """Garde-fou : un contrat vide ou un extracteur cassé ne doit pas passer pour un accord."""
    assert CONTRACT.is_file(), f"contrat introuvable : {CONTRACT}"
    assert len(CITED) >= 50, (
        f"seulement {len(CITED)} chemins extraits de {CONTRACT.name} : l'extraction est cassée")


@pytest.mark.parametrize("method,path", sorted(CITED), ids=lambda value: str(value))
def test_documented_path_exists_in_the_router(method, path):
    """Chaque chemin que le contrat cite existe vraiment dans le routeur, avec cette méthode."""
    assert (method, path) in PUBLISHED, (
        f"{method} {path} est cité dans {CONTRACT.name} mais aucune route du routeur ne le sert "
        f"(le contrat promet une route disparue ou jamais écrite)")


def test_every_route_of_the_router_is_cited_in_the_contract():
    """Chaque route publiée est citée par le contrat, sauf les adresses tolérées ci-dessus."""
    missing = sorted(PUBLISHED - CITED - set(TOLERATED_UNCITED))
    if missing:
        listing = "\n".join(f"  - {method} {path}" for method, path in missing)
        raise AssertionError(
            f"{len(missing)} route(s) du routeur ne sont citées nulle part dans "
            f"{CONTRACT.name} :\n{listing}\n"
            "Ajoute-les au contrat (section concernée), ou justifie une tolérance dans "
            "TOLERATED_UNCITED si ce n'est pas une route.")


def test_the_tolerances_name_real_routes():
    """Une tolérance ne doit pas survivre à la route qu'elle dispensait."""
    unknown = sorted(set(TOLERATED_UNCITED) - PUBLISHED)
    assert not unknown, (
        "Tolérances qui ne correspondent à aucune route : "
        + ", ".join(f"{method} {path}" for method, path in unknown))
