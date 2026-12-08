"""Job routes: the state of the long jobs, and relaunching one a restart interrupted.

GET  /api/jobs                → {"jobs": {name: state}}
POST /api/jobs/<name>/resume  → {"job": state}

A job survives a restart as `interrupted` (see server.JobBoard and the `jobs` table): the state is
kept, so an import relaunches on the same folder and the radar starts a new check. Anything else
(a finished job, a yt-dlp update) has nothing to relaunch here.
"""
from __future__ import annotations

import os
from pathlib import Path

from .. import follows, library, notices
from ..http import HttpError, route

RESUMABLE = {"interrupted", "error"}


@route("GET", "/api/jobs")
def list_jobs(req):
    return {"jobs": req.app.jobs.states()}


@route("POST", "/api/jobs/<name>/resume")
def resume(req):
    return {"job": resume_job(req.app, req.params["name"])}


def resume_job(app, name: str) -> dict:
    """Relaunch one interrupted job from the state it kept, and drop the notice that announced it."""
    state = _resume(app, name)
    with app.db() as conn:
        notices.ack(conn, f"job_interrupted:{name}")
    return state


def _resume(app, name: str) -> dict:
    job = app.jobs.get(name)
    if job is None:
        raise HttpError(404, "Travail inconnu.", "job_not_found")
    status = job.get("status")
    if status == "running":
        raise HttpError(409, "Ce travail est déjà en cours.", "job_running")
    if status not in RESUMABLE:
        raise HttpError(422, "Ce travail est terminé : il n’y a rien à relancer.", "job_not_resumable")
    if name == library.IMPORT_JOB:
        # Un import à plusieurs sources affiche « <première> et N autres » dans `path` : ce libellé
        # n’est pas un chemin. Les sources elles-mêmes sont dans `paths`.
        paths = job.get("paths")
        if isinstance(paths, list) and len(paths) > 1:
            sources = [str(p) for p in paths]
        else:
            path = job.get("path")
            if not path:
                raise HttpError(422, "Ce travail n’a plus de dossier à relancer.", "job_not_resumable")
            sources = [str(path)]
        _refuse_missing_sources(sources)
        if len(sources) > 1:
            return library.start_import(app, paths=sources)
        return library.start_import(app, sources[0])
    if name == follows.RADAR_JOB:
        return follows.start_check(app)
    raise HttpError(422, "Ce travail ne se relance pas depuis Melos.", "job_not_resumable")


def _refuse_missing_sources(sources: list[str]) -> None:
    """A source deleted or moved since the interruption: the import cannot resume, say which one.

    Without this check the import itself answers `path_invalid` with the full path, a refusal
    meant for a folder just picked, not for a job relaunched from a notice.
    """
    gone = [s for s in sources if not Path(os.path.expanduser(s)).exists()]
    if not gone:
        return
    first = Path(gone[0]).name or gone[0]
    if len(gone) == 1:
        message = f"« {first} » n’existe plus sur le Mac : l’import ne peut pas reprendre."
    else:
        others = len(gone) - 1
        message = (f"« {first} » et {others} autre{'s' if others > 1 else ''} source"
                   f"{'s' if others > 1 else ''} n’existent plus sur le Mac : "
                   "l’import ne peut pas reprendre.")
    raise HttpError(422, message, "job_not_resumable")
