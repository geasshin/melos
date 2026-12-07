"""Job routes: the state of the long jobs, and relaunching one a restart interrupted.

GET  /api/jobs                → {"jobs": {name: state}}
POST /api/jobs/<name>/resume  → {"job": state}

A job survives a restart as `interrupted` (see server.JobBoard and the `jobs` table): the state is
kept, so an import relaunches on the same folder and the radar starts a new check. Anything else
(a finished job, a yt-dlp update) has nothing to relaunch here.
"""
from __future__ import annotations

from .. import follows, library
from ..http import HttpError, route

RESUMABLE = {"interrupted", "error"}


@route("GET", "/api/jobs")
def list_jobs(req):
    return {"jobs": req.app.jobs.states()}


@route("POST", "/api/jobs/<name>/resume")
def resume(req):
    return {"job": resume_job(req.app, req.params["name"])}


def resume_job(app, name: str) -> dict:
    """Relaunch one interrupted job from the state it kept."""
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
            return library.start_import(app, paths=[str(p) for p in paths])
        path = job.get("path")
        if not path:
            raise HttpError(422, "Ce travail n’a plus de dossier à relancer.", "job_not_resumable")
        return library.start_import(app, str(path))
    if name == follows.RADAR_JOB:
        return follows.start_check(app)
    raise HttpError(422, "Ce travail ne se relance pas depuis Melos.", "job_not_resumable")
