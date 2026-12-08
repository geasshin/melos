"""L’état des longs travaux survit au redémarrage du serveur (A7, schéma 10).

Un import de dossier et une vérification du radar tenaient leur progression en mémoire : un
redémarrage les perdait et l’écran affichait un travail qui n’existait plus. Chaque état est
désormais écrit dans la table `jobs`, relu au démarrage, marqué `interrupted` s’il était en cours,
et relançable par `POST /api/jobs/<name>/resume`. Le schéma 10 répare aussi les bases neuves, qui
n’avaient pas la copie du titre, de l’artiste et de la durée dans `plays`.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from melos import db, library, notices
from melos.config import Config
from melos.http import HttpError
from melos.routes import jobs as job_routes
from melos.server import JobBoard, MelosApp

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SCHEMA_DIR = FIXTURES / "schemas"


def _restart(app) -> MelosApp:
    """Ouvrir une seconde application sur la même base, comme un serveur qui redémarre."""
    return MelosApp(Config(data_dir=app.config.data_dir, music_dir=app.config.music_dir,
                           static_dir=app.config.static_dir, background=False, network=False, port=0))


def _stored(path: Path, name: str) -> tuple[str, dict]:
    with db.connect(path) as conn:
        row = conn.execute("SELECT status, state FROM jobs WHERE name = ?", (name,)).fetchone()
    assert row is not None, f"aucun état écrit pour le travail {name}"
    return row["status"], json.loads(row["state"])


def _notice_messages(app) -> dict[str, str]:
    with app.db() as conn:
        return {item["id"]: item["message"] for item in notices.list_notices(conn)}


# ---------------------------------------------------------------- survie au redémarrage

def test_a_running_import_comes_back_interrupted_with_a_notice(app):
    folder = app.config.music_dir / "Radiohead"
    app.jobs.set(library.IMPORT_JOB, {"status": "running", "path": str(folder), "imported": 7,
                                      "started_at": db.now_iso(), "finished_at": None})
    assert _stored(app.config.db_path, "import")[0] == "running"

    restarted = _restart(app)

    job = restarted.jobs.get("import")
    assert job["status"] == "interrupted"
    assert job["path"] == str(folder), "le dossier est gardé : c’est lui qui permet de relancer"
    assert job["imported"] == 7
    assert _stored(app.config.db_path, "import")[0] == "interrupted"
    assert _notice_messages(restarted) == {
        "job_interrupted:import": "L’import du dossier Radiohead a été interrompu par un "
                                  "redémarrage.",
    }


def test_a_running_radar_check_comes_back_interrupted_with_its_notice(app):
    app.jobs.set("radar", {"status": "running", "checked": 2, "new_releases": [], "queued": 0})

    restarted = _restart(app)

    assert restarted.jobs.get("radar")["status"] == "interrupted"
    assert _notice_messages(restarted) == {
        "job_interrupted:radar": "La vérification des nouveautés a été interrompue par un "
                                 "redémarrage.",
    }


def test_a_job_left_in_an_install_step_is_interrupted_too(app):
    """La mise à jour de yt-dlp a ses propres étapes : aucune ne survit à un arrêt."""
    app.jobs.set("update", {"status": "installing", "progress": 0.85})

    restarted = _restart(app)

    assert restarted.jobs.get("update")["status"] == "interrupted"
    assert _notice_messages(restarted) == {}, "Melos n’a rien à dire d’utile sur cette mise à jour"


def test_a_finished_job_stays_done_and_says_nothing(app):
    app.jobs.set(library.IMPORT_JOB, {"status": "done", "path": "/Musique/Radiohead", "imported": 3})

    restarted = _restart(app)

    assert restarted.jobs.get("import")["status"] == "done"
    assert _notice_messages(restarted) == {}


# ---------------------------------------------------------------- écriture en base

def test_progress_is_written_at_most_once_per_second(tmp_path):
    path = tmp_path / "melos.db"
    db.init(path)
    now = [100.0]
    board = JobBoard(path, clock=lambda: now[0])

    board.set("import", {"status": "running", "progress": 0.0})
    assert _stored(path, "import")[1]["progress"] == 0.0

    now[0] = 100.2
    board.update("import", progress=0.2)
    now[0] = 100.8
    board.update("import", progress=0.8)
    assert _stored(path, "import")[1]["progress"] == 0.0, "deux rapports dans la même seconde"

    now[0] = 101.0
    board.update("import", progress=1.0)
    assert _stored(path, "import")[1]["progress"] == 1.0, "la seconde suivante écrit"


def test_a_status_change_is_written_at_once(tmp_path):
    path = tmp_path / "melos.db"
    db.init(path)
    now = [5.0]
    board = JobBoard(path, clock=lambda: now[0])
    board.set("import", {"status": "running", "progress": 0.0})

    board.update("import", progress=0.5)                     # trop tôt : pas d’écriture
    board.update("import", status="done", progress=1.0)      # changement d’état : écrite tout de suite

    status, state = _stored(path, "import")
    assert status == "done"
    assert state["progress"] == 1.0


def test_a_board_without_a_database_still_works(tmp_path):
    """Un JobBoard nu (sans chemin) reste utilisable : rien n’est écrit, tout est en mémoire."""
    board = JobBoard()
    board.set("import", {"status": "running", "progress": 0.0})
    board.update("import", progress=0.4)
    assert board.get("import")["progress"] == 0.4
    assert board.states() == {"import": {"status": "running", "progress": 0.4}}


# ---------------------------------------------------------------- relance

def test_resume_relaunches_an_interrupted_import_on_the_same_folder(app, monkeypatch, tmp_path):
    calls = []
    folder = tmp_path / "Radiohead"
    folder.mkdir()

    def fake_start(target, path):
        calls.append((target, path))
        return {"status": "running", "path": path, "imported": 0}

    monkeypatch.setattr(library, "start_import", fake_start)
    app.jobs.set(library.IMPORT_JOB, {"status": "interrupted", "path": str(folder),
                                      "imported": 4})

    assert job_routes.resume_job(app, "import") == {
        "status": "running", "path": str(folder), "imported": 0}
    assert calls == [(app, str(folder))]


def test_resume_drops_the_notice_that_announced_the_interruption(app, monkeypatch, tmp_path):
    """Relancé depuis l’iPhone, l’import ne doit plus s’annoncer interrompu en ouvrant le Mac."""
    folder = tmp_path / "Radiohead"
    folder.mkdir()
    app.jobs.set(library.IMPORT_JOB, {"status": "running", "path": str(folder), "imported": 4})
    restarted = _restart(app)
    assert "job_interrupted:import" in _notice_messages(restarted)
    monkeypatch.setattr(library, "start_import",
                        lambda target, path: {"status": "running", "path": path})

    job_routes.resume_job(restarted, "import")

    assert _notice_messages(restarted) == {}


def test_a_refused_resume_keeps_the_notice(app, tmp_path):
    """Un refus ne règle rien : la notice reste due tant que personne ne l’a fermée."""
    app.jobs.set(library.IMPORT_JOB, {"status": "running", "path": str(tmp_path / "parti")})
    restarted = _restart(app)

    with pytest.raises(HttpError):
        job_routes.resume_job(restarted, "import")

    assert "job_interrupted:import" in _notice_messages(restarted)


def test_an_import_whose_folder_is_gone_is_refused_by_name(app, monkeypatch, tmp_path):
    """Le dossier a disparu : 422 job_not_resumable, le nom du dossier, et rien ne démarre."""
    monkeypatch.setattr(library, "start_import",
                        lambda *a, **k: pytest.fail("un import a démarré sur un dossier absent"))
    app.jobs.set(library.IMPORT_JOB, {"status": "interrupted",
                                      "path": str(tmp_path / "Radiohead"), "imported": 4})

    with pytest.raises(HttpError) as caught:
        job_routes.resume_job(app, "import")

    assert caught.value.status == 422
    assert caught.value.code == "job_not_resumable"
    assert caught.value.message == ("« Radiohead » n’existe plus sur le Mac : "
                                    "l’import ne peut pas reprendre.")
    assert app.jobs.get("import")["status"] == "interrupted", "l’état reste celui d’avant"


def test_an_import_with_one_source_gone_out_of_three_is_refused(app, monkeypatch, tmp_path):
    kept = tmp_path / "Kept"
    kept.mkdir()
    gone = [tmp_path / "Parti", tmp_path / "Aussi parti"]
    monkeypatch.setattr(library, "start_import",
                        lambda *a, **k: pytest.fail("un import partiel a démarré"))
    app.jobs.set(library.IMPORT_JOB, {"status": "interrupted", "path": f"{kept} et 2 autres",
                                      "paths": [str(kept), *map(str, gone)]})

    with pytest.raises(HttpError) as caught:
        job_routes.resume_job(app, "import")

    assert caught.value.code == "job_not_resumable"
    assert caught.value.message == ("« Parti » et 1 autre source n’existent plus sur le Mac : "
                                    "l’import ne peut pas reprendre.")


def test_resume_starts_a_new_radar_check(app, monkeypatch):
    calls = []
    monkeypatch.setattr("melos.follows.start_check",
                        lambda target: calls.append(target) or {"status": "running"})
    app.jobs.set("radar", {"status": "interrupted", "checked": 3, "error": None})

    assert job_routes.resume_job(app, "radar") == {"status": "running"}
    assert calls == [app]


def test_a_finished_job_is_not_resumable(app):
    app.jobs.set(library.IMPORT_JOB, {"status": "done", "path": "/Musique/Radiohead"})
    with pytest.raises(HttpError) as caught:
        job_routes.resume_job(app, "import")
    assert caught.value.status == 422


# ---------------------------------------------------------------- routes

def test_the_jobs_route_lists_every_state(client, app):
    app.jobs.set("import", {"status": "interrupted", "path": "/Musique/Radiohead", "imported": 2})
    app.jobs.set("radar", {"status": "done", "checked": 3})

    status, body = client.get("/api/jobs")

    assert status == 200
    assert body["jobs"]["import"]["status"] == "interrupted"
    assert body["jobs"]["import"]["imported"] == 2
    assert body["jobs"]["radar"]["checked"] == 3
    assert set(body["jobs"]) == {"import", "radar"}


def test_the_resume_route_answers_404_409_and_422(client, app):
    status, body = client.post("/api/jobs/inconnu/resume")
    assert status == 404
    assert body["error"]["code"] == "job_not_found"

    app.jobs.set(library.IMPORT_JOB, {"status": "running", "path": "/Musique/Radiohead"})
    status, body = client.post("/api/jobs/import/resume")
    assert status == 409
    assert body["error"]["code"] == "job_running"

    app.jobs.set(library.IMPORT_JOB, {"status": "done", "path": "/Musique/Radiohead"})
    status, body = client.post("/api/jobs/import/resume")
    assert status == 422
    assert body["error"]["code"] == "job_not_resumable"

    app.jobs.set(library.IMPORT_JOB, {"status": "interrupted", "path": "/Musique/Disparu"})
    status, body = client.post("/api/jobs/import/resume")
    assert status == 422
    assert body["error"] == {"code": "job_not_resumable",
                             "message": "« Disparu » n’existe plus sur le Mac : "
                                        "l’import ne peut pas reprendre."}


def test_the_import_and_radar_routes_say_interrupted(client, app):
    app.jobs.set(library.IMPORT_JOB, {"status": "interrupted", "path": "/Musique/Radiohead",
                                      "imported": 5, "errors": []})
    app.jobs.set("radar", {"status": "interrupted", "checked": 1, "new_releases": [], "queued": 0})

    status, body = client.get("/api/library/import")
    assert status == 200
    assert body["job"]["status"] == "interrupted"
    assert body["job"]["imported"] == 5, "la forme de l’état ne change pas, seul le statut"

    status, body = client.get("/api/radar")
    assert status == 200
    assert body["job"]["status"] == "interrupted"
    assert body["job"]["checked"] == 1


# ---------------------------------------------------------------- schéma 10 : les colonnes de plays

def test_a_new_database_has_the_play_columns(tmp_path):
    path = tmp_path / "neuve.db"
    db.init(path)
    with db.connect(path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(plays)")}
    assert {"title", "artist", "duration"} <= columns


def test_a_play_table_without_its_copies_gains_them(tmp_path):
    """Garde-fou de la migration 10 : une table d’écoutes sans copie du titre la reçoit.

    Aucune base réelle n’est dans ce cas (la migration 5 tourne aussi à la création d’une base
    neuve, voir tests/test_migrations.py) : la table est construite ici à la main, telle que le
    seul bloc SCHEMA des versions 5 à 9 la décrivait, pour que le garde-fou reste prouvé.
    """
    path = tmp_path / "v9.db"
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript((SCHEMA_DIR / "v8.sql").read_text(encoding="utf-8"))
        conn.executescript("""
            DROP TABLE plays;
            CREATE TABLE plays (
                id          INTEGER PRIMARY KEY,
                track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
                played_at   TEXT NOT NULL,
                seconds     REAL,
                completed   INTEGER NOT NULL DEFAULT 0
            );
        """)
        conn.execute("PRAGMA user_version = 9")
        conn.execute("INSERT INTO artists (id, name, name_key, created_at) "
                     "VALUES (1, 'Angèle', 'angele', '2026-11-01T10:00:00Z')")
        conn.execute("INSERT INTO tracks (id, title, artist_id, path, source, added_at) "
                     "VALUES (1, 'Bruxelles', 1, 'music/01.m4a', 'import', '2026-11-01T10:00:00Z')")
        conn.execute("INSERT INTO plays (id, track_id, played_at, seconds, completed) "
                     "VALUES (1, 1, '2026-11-02T21:00:00Z', 210.5, 1)")
        conn.commit()
        assert {row[1] for row in conn.execute("PRAGMA table_info(plays)")} == {
            "id", "track_id", "played_at", "seconds", "completed"}
    finally:
        conn.close()

    db.init(path)

    with db.connect(path) as conn:
        assert {row[1] for row in conn.execute("PRAGMA table_info(plays)")} >= {
            "title", "artist", "duration"}
        play = dict(conn.execute("SELECT * FROM plays WHERE id = 1").fetchone())
    assert play["seconds"] == pytest.approx(210.5), "l’écoute existante est intacte"
    assert play["title"] is None, "la colonne apparaît vide : cette base ne l’avait jamais remplie"
