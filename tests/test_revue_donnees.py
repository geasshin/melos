"""Relecture des données du 7 décembre : ce que l’utilisateur pouvait perdre, ou lire de faux.

Chaque test décrit un défaut constaté par une sonde sur le code d’avant la correction : une fusion
d’artistes qui effaçait le like et la pochette choisie d’un album, une suppression d’album qui
disait « rien n’a été supprimé » après avoir vidé une partie de l’album, le catalogue qui
remplaçait une pochette choisie à la main, un import à plusieurs sources impossible à relancer,
une restauration refusée après avoir déjà remplacé la base, un fichier relié qui gardait le niveau
sonore de l’ancien, et un titre qui cachait la pochette choisie pour son album.
"""
from __future__ import annotations

import os
import shutil
import time
import zipfile
from pathlib import Path

import pytest

from conftest import FIXTURES, add_track
from melos import backup, library, models, trash
from melos.routes import jobs as job_routes
from test_covers import _png
from test_library import FakeCatalogue, _catalogue_payload, _tagged_folder


def _copy(directory: Path, name: str, source: str = "tone-a.m4a") -> Path:
    target = directory / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / source, target)
    return target


def _artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()[0])


def _albums(app) -> list[dict]:
    with app.db() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM albums ORDER BY id")]


# ---------------------------------------------------------------- fusion d’artistes

def _two_artists_one_album_title(app, tmp_path) -> tuple[int, int]:
    add_track(app, _copy(tmp_path, "a.m4a"), "Aube", "Ancien Nom", "Commun")
    add_track(app, _copy(tmp_path, "b.m4a"), "Brume", "Nouveau Nom", "Commun")
    return _artist_id(app, "Ancien Nom"), _artist_id(app, "Nouveau Nom")


def test_merge_keeps_the_like_the_chosen_cover_and_the_year_of_the_absorbed_album(app, client, tmp_path):
    """L’album de l’ancien artiste disparaissait avec son like, sa pochette choisie et son année."""
    old, new = _two_artists_one_album_title(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE albums SET liked = 1, liked_at = '2026-01-02T00:00:00Z', cover = 'choisie.jpg', "
                     "cover_locked = 1, year = 1999, deezer_id = 77 WHERE artist_id = ?", (old,))
        conn.execute("UPDATE albums SET liked = 0, liked_at = NULL, cover = 'fichier.jpg', "
                     "cover_locked = 0, year = NULL, deezer_id = NULL WHERE artist_id = ?", (new,))

    status, _ = client.post(f"/api/artists/{old}/merge", {"into": new})

    assert status == 200
    [album] = _albums(app)
    assert album["artist_id"] == new
    assert album["liked"] == 1 and album["liked_at"] == "2026-01-02T00:00:00Z"
    assert album["cover"] == "choisie.jpg" and album["cover_locked"] == 1
    assert album["year"] == 1999 and album["deezer_id"] == 77


def test_merge_never_replaces_what_the_kept_album_already_had(app, client, tmp_path):
    old, new = _two_artists_one_album_title(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE albums SET liked = 0, cover = 'ancienne.jpg', cover_locked = 0, year = 1999, "
                     "deezer_id = 77 WHERE artist_id = ?", (old,))
        conn.execute("UPDATE albums SET liked = 1, liked_at = '2026-03-03T00:00:00Z', cover = 'gardee.jpg', "
                     "cover_locked = 1, year = 2001, deezer_id = 88 WHERE artist_id = ?", (new,))

    status, _ = client.post(f"/api/artists/{old}/merge", {"into": new})

    assert status == 200
    [album] = _albums(app)
    assert album["liked"] == 1 and album["liked_at"] == "2026-03-03T00:00:00Z"
    assert album["cover"] == "gardee.jpg" and album["cover_locked"] == 1
    assert album["year"] == 2001 and album["deezer_id"] == 88


# ---------------------------------------------------------------- suppression d’un album

def test_album_deletion_says_what_already_went_when_one_file_is_refused(app, client, monkeypatch):
    music = Path(app.music_dir())
    for name in ("a", "b", "c"):
        add_track(app, _copy(music, f"{name}.m4a"), name.upper(), "Groupe", "Disque", managed=1)
    album_id = _albums(app)[0]["id"]

    def refuse_b(path):
        if str(path).endswith("b.m4a"):
            raise trash.TrashError(trash.MESSAGE)
        Path(path).unlink()

    monkeypatch.setattr(trash, "move_to_trash", refuse_b)

    status, body = client.delete(f"/api/albums/{album_id}?delete_file=1")

    assert status == 500 and body["error"]["code"] == "trash_failed"
    message = body["error"]["message"]
    assert "Rien n’a été supprimé" not in message
    assert "2 morceaux ont été supprimés" in message
    assert body["error"]["deleted"] == 2 and body["error"]["files"] == 2
    with app.db() as conn:
        assert [r[0] for r in conn.execute("SELECT title FROM tracks")] == ["B"]


def test_album_deletion_refused_at_once_still_says_nothing_went(app, client, monkeypatch):
    music = Path(app.music_dir())
    add_track(app, _copy(music, "a.m4a"), "A", "Groupe", "Disque", managed=1)
    album_id = _albums(app)[0]["id"]

    def refuse(path):
        raise trash.TrashError(trash.MESSAGE)

    monkeypatch.setattr(trash, "move_to_trash", refuse)

    status, body = client.delete(f"/api/albums/{album_id}?delete_file=1")

    assert status == 500 and body["error"]["message"] == trash.MESSAGE


# ---------------------------------------------------------------- catalogue et pochette choisie

def _imported_album_with_a_chosen_cover(app, tmp_path) -> Path:
    """Un album importé hors réseau, dont la pochette a été choisie à la main (et n’est pas carrée)."""
    app.config.network = False
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"], album="Deux frères")
    library.import_folder(app, str(folder))
    app.config.covers_dir.mkdir(parents=True, exist_ok=True)
    (app.config.covers_dir / "choisie.png").write_bytes(_png(400, 225))
    with app.db() as conn:
        conn.execute("UPDATE albums SET cover = 'choisie.png', cover_locked = 1")
    for path in sorted(folder.glob("*.m4a")):  # un fichier retouché : l’import relit ses tags
        stat = path.stat()
        os.utime(path, (stat.st_atime + 5, stat.st_mtime + 5))
    return folder


def test_the_catalogue_never_replaces_a_cover_chosen_by_hand(app, tmp_path, monkeypatch):
    folder = _imported_album_with_a_chosen_cover(app, tmp_path)
    monkeypatch.setattr(library.covers, "save_remote_cover",
                        lambda covers_dir, url: ("catalogue.jpg", b"jpg"))
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])

    result = library.import_folder(app, str(folder))

    assert result["matched"] == 1
    [album] = _albums(app)
    assert album["deezer_id"] == 11524812
    assert album["cover"] == "choisie.png" and album["cover_locked"] == 1


def test_an_import_joining_another_row_keeps_the_cover_chosen_for_it(app, tmp_path, monkeypatch):
    """L’album importé rejoint la fiche d’un téléchargement : la pochette choisie part avec lui."""
    folder = _imported_album_with_a_chosen_cover(app, tmp_path)
    with app.db() as conn:
        other_artist = models.upsert_artist(conn, "PNL (téléchargé)")
        conn.execute("INSERT INTO albums (title, title_key, artist_id, cover, deezer_id, created_at) "
                     "VALUES ('Deux frères (Deluxe)', 'deux freres deluxe', ?, 'telechargee.jpg', "
                     "11524812, '2026-01-01T00:00:00Z')", (other_artist,))
        target = conn.execute("SELECT id FROM albums WHERE deezer_id = 11524812").fetchone()[0]
    monkeypatch.setattr(library.covers, "save_remote_cover",
                        lambda covers_dir, url: ("catalogue.jpg", b"jpg"))
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(tracks=["Menace", "Autre temps", "Fin"])])

    library.import_folder(app, str(folder))

    [album] = _albums(app)
    assert album["id"] == target
    assert album["cover"] == "choisie.png" and album["cover_locked"] == 1


# ---------------------------------------------------------------- reprise d’un import

def test_resume_relaunches_every_source_of_a_multi_source_import(app, tmp_path, monkeypatch):
    one, two = tmp_path / "un", tmp_path / "deux"
    one.mkdir()
    two.mkdir()
    calls = []

    def fake_start(target, path=None, paths=None):
        calls.append({"path": path, "paths": paths})
        return {"status": "running"}

    monkeypatch.setattr(library, "start_import", fake_start)
    app.jobs.set(library.IMPORT_JOB, {"status": "interrupted",
                                      "path": library._sources_label([one, two]),
                                      "paths": [str(one), str(two)]})

    job_routes.resume_job(app, "import")

    assert calls == [{"path": None, "paths": [str(one), str(two)]}]


def test_resume_of_a_multi_source_import_really_runs(app, client, tmp_path):
    """Sans faux : l’état écrit par un vrai import à deux sources se relance tel quel."""
    one = _tagged_folder(tmp_path / "un", ["Aube"], album="Un")
    two = _tagged_folder(tmp_path / "deux", ["Brume"], album="Deux")
    app.jobs.set(library.IMPORT_JOB, {"status": "interrupted",
                                      "path": library._sources_label([one, two]),
                                      "paths": [str(one), str(two)]})

    status, body = client.post("/api/jobs/import/resume")

    assert status == 200, body
    assert body["job"]["paths"] == [str(one), str(two)]
    deadline = time.monotonic() + 10
    while (app.jobs.get(library.IMPORT_JOB) or {}).get("status") == "running":
        assert time.monotonic() < deadline, "l’import relancé ne finit pas"
        time.sleep(0.05)
    assert app.jobs.get(library.IMPORT_JOB)["imported"] == 2


# ---------------------------------------------------------------- restauration

def test_restore_refuses_a_bad_cover_path_before_touching_the_database(app, tmp_path):
    add_track(app, tmp_path / "t1.m4a", "Aube", "Alpha")
    archive = backup.export(app)
    add_track(app, tmp_path / "t2.m4a", "Brume", "Alpha")
    bad = backup.backups_dir(app) / "melos-chemin.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(bad, "w") as target:
        for info in source.infolist():
            target.writestr(info, source.read(info))
        target.writestr("covers/../hors.jpg", b"\xff\xd8\xff")
    before = sorted(p.name for p in backup.backups_dir(app).iterdir())

    with pytest.raises(backup.BackupError) as err:
        backup.restore(app, bad.name)

    assert "pochette invalide" in str(err.value)
    with app.db() as conn:
        assert sorted(r[0] for r in conn.execute("SELECT title FROM tracks")) == ["Aube", "Brume"]
    assert sorted(p.name for p in backup.backups_dir(app).iterdir()) == before  # aucune archive de sécurité
    assert not (app.config.covers_dir.parent / "hors.jpg").exists()


# ---------------------------------------------------------------- relier un fichier

def test_relinking_to_another_file_forgets_the_old_loudness(app, client, tmp_path):
    first = _copy(tmp_path / "avant", "titre.m4a")
    track_id = add_track(app, first, "Titre", "Groupe", mtime=first.stat().st_mtime)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET loudness = -9.0, loudness_at = '2026-12-01T00:00:00Z', "
                     "duration = NULL WHERE id = ?", (track_id,))
    first.unlink()
    other = _copy(tmp_path / "apres", "titre.mp3", "tone-b.mp3")

    status, _ = client.post(f"/api/tracks/{track_id}/relink", {"path": str(other)})

    assert status == 200
    with app.db() as conn:
        row = conn.execute("SELECT loudness, loudness_at FROM tracks WHERE id = ?", (track_id,)).fetchone()
    assert row["loudness"] is None and row["loudness_at"] is None


def test_relinking_the_same_moved_file_keeps_its_loudness(app, client, tmp_path):
    first = _copy(tmp_path / "avant", "titre.m4a")
    track_id = add_track(app, first, "Titre", "Groupe", mtime=first.stat().st_mtime)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET loudness = -9.0, loudness_at = '2026-12-01T00:00:00Z', "
                     "duration = NULL WHERE id = ?", (track_id,))
    moved = tmp_path / "apres" / "titre.m4a"
    moved.parent.mkdir()
    os.rename(first, moved)  # un déplacement garde la taille et la date

    status, _ = client.post(f"/api/tracks/{track_id}/relink", {"path": str(moved)})

    assert status == 200
    with app.db() as conn:
        row = conn.execute("SELECT loudness FROM tracks WHERE id = ?", (track_id,)).fetchone()
    assert row["loudness"] == -9.0


# ---------------------------------------------------------------- pochette choisie et titres

def test_a_track_of_an_album_with_a_chosen_cover_shows_that_cover(app, client, tmp_path):
    """Un titre arrivé après le choix (import, téléchargement) gardait sa propre image."""
    add_track(app, _copy(tmp_path, "a.m4a"), "Aube", "Groupe", "Disque")
    album_id = _albums(app)[0]["id"]
    with app.db() as conn:
        conn.execute("UPDATE albums SET cover = 'choisie.jpg', cover_locked = 1 WHERE id = ?", (album_id,))
    add_track(app, _copy(tmp_path, "b.m4a"), "Brume", "Groupe", "Disque", cover="integree.jpg")

    status, body = client.get(f"/api/albums/{album_id}")

    assert status == 200
    assert {t["title"]: t["cover"] for t in body["tracks"]} == {
        "Aube": "/media/covers/choisie.jpg", "Brume": "/media/covers/choisie.jpg"}


def test_an_unlocked_album_still_lets_a_track_show_its_own_cover(app, client, tmp_path):
    add_track(app, _copy(tmp_path, "a.m4a"), "Aube", "Groupe", "Disque", cover="integree.jpg")
    album_id = _albums(app)[0]["id"]
    with app.db() as conn:
        conn.execute("UPDATE albums SET cover = 'album.jpg', cover_locked = 0 WHERE id = ?", (album_id,))

    status, body = client.get(f"/api/albums/{album_id}")

    assert body["tracks"][0]["cover"] == "/media/covers/integree.jpg"


def test_a_playlist_mosaic_shows_the_cover_chosen_for_the_album(app, client, tmp_path):
    from melos import playlists

    first = add_track(app, _copy(tmp_path, "a.m4a"), "Aube", "Groupe", "Disque", cover="integree.jpg")
    album_id = _albums(app)[0]["id"]
    with app.db() as conn:
        conn.execute("UPDATE albums SET cover = 'choisie.jpg', cover_locked = 1 WHERE id = ?", (album_id,))
        playlist_id = playlists.create(conn, "Essai", [first])

    status, body = client.get(f"/api/playlists/{playlist_id}")

    assert status == 200
    assert body["playlist"]["covers"] == ["/media/covers/choisie.jpg"]


def test_the_listening_recap_keeps_the_covers_after_an_album_cover_is_chosen(app, tmp_path):
    """Choisir une pochette efface celle des titres : le bilan, qui ne lisait que celle du titre,
    les montrait ensuite sans image."""
    from datetime import date

    from melos import covers, stats

    track_id = add_track(app, _copy(tmp_path, "a.m4a"), "Aube", "Groupe", "Disque", cover="integree.jpg")
    album_id = _albums(app)[0]["id"]
    with app.db() as conn:
        conn.executemany("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, 60, 1)",
                         [(track_id, f"2026-03-02T{h:02d}:00:00") for h in range(8, 14)])
    chosen = covers.set_album_cover(app, album_id, data=_png(64, 64))["cover"]

    recap = stats.summary(app, 2026, today=date(2026, 3, 6))

    assert recap["top"]["tracks"][0]["cover"] == chosen
    assert recap["top"]["artists"][0]["cover"] == chosen
    assert recap["discoveries"]["revelation"]["cover"] == chosen
    assert [o["cover"] for o in recap["obsessions"]] == [chosen]
