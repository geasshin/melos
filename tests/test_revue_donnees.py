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
