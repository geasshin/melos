"""OWNER: mises à jour de l’application.

GET  /api/update           → updates.state(app)      dernier état connu, sans réseau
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
    return updates.state(req.app)


@route("POST", "/api/update/check")
def check(req):
    return updates.check(req.app, force=True)


@route("POST", "/api/update/install")
def install(req):
    try:
        return updates.install(req.app)
    except updates.UpdateError as exc:
        raise HttpError(422, str(exc), "update_refused") from exc
