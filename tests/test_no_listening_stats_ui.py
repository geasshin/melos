"""Décision H6 (9 décembre 2026) : aucune statistique d’écoute pour l’utilisateur.

« Ton mois » et « Ton année » quittent l’interface : ni route, ni vue chargée, ni lien. Le calcul reste
côté serveur (`melos/stats.py`, `/api/stats`), dormant pour le récap de décembre (D12), et la vue
d’origine attend dans `docs/wrapped/`. L’Historique d’écoute reste joignable depuis les Réglages.

Ces tests lisent les fichiers servis, sans navigateur : le parcours réel est `scripts/qa_flow_no_stats.js`.
"""
from __future__ import annotations

import re
from pathlib import Path

import melos.routes  # noqa: F401  (importer enregistre toutes les routes sur le routeur)
from melos.http import router

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"

# Ce qu’aucun fichier servi ne doit plus contenir : les adresses des pages, leurs libellés, l’appel
# au calcul. La casse est ignorée (« TON ANNÉE » était le titre de l’affiche partagée).
FORBIDDEN = [r"/bilan", r"/mois\b", r"ton mois", r"ton année", r"/api/stats", r"views/recap", r"views/month"]


def _router_routes() -> list[tuple[str, str]]:
    text = (STATIC / "js" / "router.js").read_text(encoding="utf-8")
    block = text[text.index("const ROUTES"):text.index("];", text.index("const ROUTES"))]
    return re.findall(r"\['([^']+)',\s*'([^']+)'\]", block)


def test_the_router_has_no_listening_stats_page():
    routes = _router_routes()
    assert routes, "ROUTES introuvable dans router.js"
    stats = [(path, view) for path, view in routes
             if path.startswith(("/bilan", "/mois")) or view in {"recap", "month"}]
    assert not stats, f"pages de statistiques encore routées : {stats}"


def test_listening_history_stays_reachable():
    assert ("/historique", "history") in _router_routes()
    settings = (STATIC / "js" / "views" / "settings.js").read_text(encoding="utf-8")
    assert "link('/historique')" in settings


def test_no_served_file_links_to_the_stats():
    hits = []
    for path in sorted(STATIC.rglob("*")):
        if not path.is_file() or path.suffix not in {".js", ".mjs", ".css", ".html", ".webmanifest"}:
            continue
        if "vendor" in path.parts:
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for pattern in FORBIDDEN:
                if re.search(pattern, line, re.I):
                    hits.append(f"{path.relative_to(ROOT)}:{n}: {line.strip()[:100]}")
    assert not hits, "l’interface montre encore les statistiques :\n" + "\n".join(hits)


def test_the_server_keeps_its_stats_routes():
    served = {(m, r.pattern) for r in router.routes for m in r.methods}
    assert ("GET", "/api/stats") in served
    assert ("POST", "/api/stats/playlist") in served
    assert (ROOT / "docs" / "wrapped" / "recap.js").is_file()
