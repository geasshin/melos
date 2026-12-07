"""OWNER: serveur permanent (agent launchd).

GET  /api/service              → service.status()
POST /api/service/install      → service.install(app)
POST /api/service/uninstall    → service.uninstall()
POST /api/service/repair       → service.repair(app)   # 409 not_bundle hors de Melos.app

Hors de l’application macOS, `available` vaut false et `install` répond 422 : il n’y a pas de
bundle à faire tourner en permanence. `repair` est plus strict encore : sans `MELOS_BUNDLE=1`,
il répond 409 `not_bundle`, parce qu’il réécrit un agent qui doit pointer sur un bundle livré.
"""
from __future__ import annotations

from .. import service
from ..http import HttpError, route


@route("GET", "/api/service")
def get(req):
    return service.status()


@route("POST", "/api/service/install")
def install(req):
    try:
        return service.install(req.app)
    except service.ServiceError as exc:
        raise HttpError(422, str(exc), "service_refused") from exc


@route("POST", "/api/service/uninstall")
def uninstall(req):
    try:
        return service.uninstall()
    except service.ServiceError as exc:
        raise HttpError(422, str(exc), "service_refused") from exc


@route("POST", "/api/service/repair")
def repair(req):
    try:
        return service.repair(req.app)
    except service.NotBundledError as exc:
        raise HttpError(409, str(exc), "not_bundle") from exc
    except service.ServiceError as exc:
        raise HttpError(422, str(exc), "service_refused") from exc
