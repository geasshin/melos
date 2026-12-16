"""C-52 et C-53 : quand la plateforme refuse.

C-52 : le 11 décembre 2026, un refus « confirm you’re not a bot » a fait échouer 781 téléchargements
d’affilée, chacun retenté, depuis la seule adresse possible. Au premier refus, la file s’arrête, le
titre reste en attente, et « Reprendre » la relance.

C-53 : une vidéo réservée aux adultes faisait échouer le titre avec la phrase de la vérification ;
la version suivante de la recherche, si elle est prouvable, est essayée.
"""
from __future__ import annotations

import shutil

import pytest

from conftest import FIXTURES
from melos import dlqueue, downloader
from test_downloader import job_row, make_job, no_cover  # noqa: F401 - fixture

BOT = "ERROR: [youtube] AAA: Sign in to confirm you’re not a bot. Use --cookies-from-browser or --cookies"
AGE = "ERROR: [youtube] AAA: Sign in to confirm your age. This video may be inappropriate for some users."


@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(downloader, "_now", lambda: now[0])
    return now


def _refusing(monkeypatch, message, accept=()):
    calls: list[str] = []

    def fake(app, video_id, target_stem, progress):
        calls.append(video_id)
        if video_id in accept:
            path = str(target_stem) + ".m4a"
            shutil.copy(FIXTURES / "tone-a.m4a", path)
            return path
        raise RuntimeError(message.replace("AAA", video_id))

    monkeypatch.setattr(downloader, "download_audio", fake)
    return calls


# ---------------------------------------------------------------- C-52

def test_a_bot_refusal_pauses_the_queue_and_keeps_the_title_waiting(app, monkeypatch, no_cover, clock):
    calls = _refusing(monkeypatch, BOT)
    first = make_job(app, source="album", video_id="vid00000001")
    second = make_job(app, source="album", video_id="vid00000002")

    downloader.process(app, first)

    row = job_row(app, first)
    assert row["status"] == "queued" and row["error"] is None and row["attempts"] == 0
    assert downloader.queue_paused_until(app) == clock[0] + 3600
    # Le fil ne prend plus rien tant que la pause court : le second titre n’a pas été tenté.
    assert job_row(app, second)["status"] == "queued" and calls == ["vid00000001"]


def test_the_worker_does_not_pick_a_job_while_paused(app, monkeypatch, no_cover, clock):
    make_job(app, source="album", video_id="vid00000001")
    downloader.pause_queue(app)
    worker = downloader.DownloadWorker(app)
    calls: list[str] = []
    waits: list[float] = []

    def fake(app_, video_id, target_stem, progress):
        calls.append(video_id)
        worker._halt.set()  # un seul tour : le fil ne doit jamais arriver ici
        raise RuntimeError(BOT)

    def wait(timeout=None):
        waits.append(timeout)
        worker._halt.set()
        return True

    monkeypatch.setattr(downloader, "download_audio", fake)
    monkeypatch.setattr(worker._wake, "wait", wait)
    monkeypatch.setattr(worker._halt, "wait", lambda timeout=None: True)
    worker.run()
    assert calls == [] and waits and waits[0] <= 30


def test_a_refusal_that_returns_doubles_the_pause_up_to_eight_hours(app, clock):
    lengths = []
    for _ in range(6):
        until = downloader.pause_queue(app)
        lengths.append(until - clock[0])
        clock[0] = until + 600  # le refus revient dix minutes après la reprise
    assert lengths == [3600, 7200, 14400, 28800, 28800, 28800]
    clock[0] += 7 * 3600  # sept heures sans refus : on repart d’une heure
    assert downloader.pause_queue(app) - clock[0] == 3600


def test_resume_restarts_the_queue_at_once(app, client, clock):
    downloader.pause_queue(app)
    status, listing = client.get("/api/downloads")
    assert status == 200 and listing["paused_until"].endswith("Z")
    assert client.post("/api/downloads/resume", {}) == (200, {"paused_until": None})
    assert downloader.queue_paused_until(app) is None
    assert client.get("/api/downloads")[1]["paused_until"] is None


def test_a_paused_queue_releases_itself(app, clock):
    downloader.pause_queue(app)
    clock[0] += 3601
    assert downloader.queue_paused_until(app) is None


# ---------------------------------------------------------------- C-53

def _resolve_with(monkeypatch, candidates, reference=3.0):
    monkeypatch.setattr("melos.search.resolve_track", lambda *a, **k: {
        "best": candidates[0] if candidates else None, "needs_choice": False, "candidates": candidates,
        "reference_duration": reference})


def _cand(video_id, title="Monkeys Spinning Monkeys", artist="Kevin MacLeod", duration=3.0):
    return {"video_id": video_id, "title": title, "artist": artist, "duration": duration}


def test_an_age_restricted_video_falls_back_on_the_next_version(app, monkeypatch, no_cover):
    calls = _refusing(monkeypatch, AGE, accept={"vidclean0001"})
    _resolve_with(monkeypatch, [_cand("vidadult0001"), _cand("vidclean0001")])
    job = make_job(app, source="album", video_id=None, ref_duration=3.0, thumbnail=None)

    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "done" and row["video_id"] == "vidclean0001", row
    assert calls == ["vidadult0001", "vidclean0001"]


def test_an_unprovable_alternative_is_never_taken(app, monkeypatch, no_cover):
    """Une autre vidéo qui n’est pas le même morceau (titre différent) ne part pas : le titre échoue,
    avec la phrase qui dit pourquoi."""
    calls = _refusing(monkeypatch, AGE, accept={"vidother0001"})
    _resolve_with(monkeypatch, [_cand("vidadult0001"), _cand("vidother0001", title="Autre Chose", duration=200.0)])
    job = make_job(app, source="album", video_id=None, ref_duration=3.0, thumbnail=None)

    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "error" and calls == ["vidadult0001"]
    assert row["error"] == downloader.USER_ERRORS["restricted"]
    assert downloader.queue_paused_until(app) is None  # une vidéo restreinte n’arrête pas la file


def test_age_and_bot_are_told_apart():
    assert downloader.is_age_gate(AGE) and not downloader.is_bot_block(AGE)
    assert downloader.is_bot_block(BOT) and not downloader.is_age_gate(BOT)
    assert not downloader.is_bot_block("ERROR: HTTP Error 403: Forbidden")
