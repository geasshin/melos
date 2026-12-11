"""L’écoute d’une version avant de la choisir (11 décembre 2026).

Un refus de cohérence ne jette plus le morceau : le job passe en `choice` avec les trois versions les
plus proches, chacune écoutable. Le fichier est préparé une seule fois dans le dossier de travail,
servi avec Range, puis effacé au choix, à l’annulation ou à l’effacement des échecs.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from conftest import FIXTURES
from melos import dlqueue, downloader

CANDIDATES = [
    {"video_id": "aaaaaaaaaaa", "title": "Menace", "artist": "PNL", "duration": 171,
     "score": 55, "reasons": [], "flags": [], "unverified": True},
    {"video_id": "bbbbbbbbbbb", "title": "Menace (Live)", "artist": "PNL", "duration": 190,
     "score": 50, "reasons": [], "flags": [], "unverified": True},
]


@pytest.fixture
def fake_download(monkeypatch):
    calls: list[str] = []

    def fake(app, video_id, target_stem, progress):
        calls.append(video_id)
        path = str(target_stem) + ".m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", path)
        return path

    monkeypatch.setattr(downloader, "download_audio", fake)
    return calls


def choice_job(app, *, status="choice") -> int:
    with app.db() as conn:
        job = dlqueue.create_download(conn, source="album", title="Menace", artist="PNL",
                                      album="Deux frères", ref_duration=188.0, status=status)
        if status == "choice":
            dlqueue.update_download(conn, job, candidates=CANDIDATES)
    return job


def preview_folder(app):
    return Path(app.music_dir()) / downloader.TEMP_DIR_NAME / "preview"


def test_the_first_listen_prepares_the_file_once(app, client, fake_download):
    job = choice_job(app)
    status, body = client.post(f"/api/downloads/{job}/preview", {"video_id": "aaaaaaaaaaa"})
    assert status == 200 and body["url"] == f"/api/downloads/{job}/preview/aaaaaaaaaaa"
    assert body["duration"] == 171

    prepared = list(preview_folder(app).glob(f"{job}-*.m4a"))
    assert len(prepared) == 1 and prepared[0].name == f"{job}-aaaaaaaaaaa.m4a"

    status, again = client.post(f"/api/downloads/{job}/preview", {"video_id": "aaaaaaaaaaa"})
    assert status == 200 and fake_download == ["aaaaaaaaaaa"], "le second appui ne retélécharge pas"


def test_the_prepared_file_is_served_with_range(app, client, fake_download):
    job = choice_job(app)
    client.post(f"/api/downloads/{job}/preview", {"video_id": "aaaaaaaaaaa"})

    status, headers, payload = client.get(f"/api/downloads/{job}/preview/aaaaaaaaaaa", raw=True)
    assert status == 200
    assert headers["content-type"] == "audio/mp4"
    assert len(payload) > 1000

    status, headers, payload = client.get(f"/api/downloads/{job}/preview/aaaaaaaaaaa",
                                          headers={"Range": "bytes=0-99"}, raw=True)
    assert status == 206 and headers["content-range"].startswith("bytes 0-99/") and len(payload) == 100


def test_the_file_is_not_ready_before_the_first_listen(app, client):
    job = choice_job(app)
    status, body = client.get(f"/api/downloads/{job}/preview/aaaaaaaaaaa")
    assert status == 404 and body["error"]["code"] == "preview_not_ready"


def test_a_version_outside_the_choice_is_refused(app, client, fake_download):
    job = choice_job(app)
    status, body = client.post(f"/api/downloads/{job}/preview", {"video_id": "zzzzzzzzzzz"})
    assert status == 422 and body["error"]["code"] == "candidate_unknown"
    status, body = client.post(f"/api/downloads/{job}/preview", {"video_id": "../../etc/passwd"})
    assert status == 422 and body["error"]["code"] == "video_required"


def test_only_a_job_waiting_for_a_choice_can_be_listened(app, client, fake_download):
    job = choice_job(app, status="queued")
    status, body = client.post(f"/api/downloads/{job}/preview", {"video_id": "aaaaaaaaaaa"})
    assert status == 409 and body["error"]["code"] == "not_choosing"


def test_choosing_cleans_the_prepared_file(app, client, fake_download):
    job = choice_job(app)
    client.post(f"/api/downloads/{job}/preview", {"video_id": "aaaaaaaaaaa"})
    assert list(preview_folder(app).glob(f"{job}-*"))

    status, body = client.post(f"/api/downloads/{job}/choose", {"video_id": "aaaaaaaaaaa"})
    assert status == 200 and body["download"]["status"] == "queued"
    assert list(preview_folder(app).glob(f"{job}-*")) == []


def test_clearing_removes_only_the_removed_jobs_previews(app, client, fake_download):
    failed = choice_job(app, status="error")
    waiting = choice_job(app)
    folder = preview_folder(app)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{failed}-aaaaaaaaaaa.m4a").write_bytes(b"x")
    client.post(f"/api/downloads/{waiting}/preview", {"video_id": "bbbbbbbbbbb"})
    assert len(list(folder.glob("*"))) == 2

    status, body = client.post("/api/downloads/clear?status=failed")
    assert status == 200 and body["cleared"] == 1
    assert [p.name for p in folder.glob("*")] == [f"{waiting}-bbbbbbbbbbb.m4a"], \
        "l’échec effacé emporte son écoute, le choix en cours garde la sienne"

    status, body = client.delete(f"/api/downloads/{waiting}")
    assert status == 200 and list(folder.glob("*")) == []
