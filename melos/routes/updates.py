"""OWNER: mises à jour de l’application.

GET  /api/update           → updates.state(app)      dernier état connu ; réveille un contrôle
                                                      en fond si le cache a plus de 30 minutes
POST /api/update/check     → updates.check(app, force=True)
POST /api/update/install   → updates.install(app)    démarre le remplacement, 409 si refusé

`install` refuse hors de l’application macOS (422) : en ligne de commande, la mise à jour se
fait par `git pull` et le script `scripts/release.sh`.
"""
from __future__ import annotations

from .. import updates
from ..http import HttpError, route


@route("GET", "/api/update")
def get(req):
    # L'avis ne peut pas attendre le contrôle de 11 h : la lecture réveille un contrôle de fond
    # quand le cache a plus de trente minutes, et répond avec ce qu'elle savait déjà.
    known = updates.state(req.app)
    updates.refresh_if_stale(req.app)
    return known


@route("POST", "/api/update/check")
def check(req):
    return updates.check(req.app, force=True)


@route("POST", "/api/update/install")
def install(req):
    try:
        return updates.install(req.app)
    except updates.UpdateError as exc:
        raise HttpError(422, str(exc), "update_refused") from exc
