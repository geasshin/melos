"""Réimport d’un fichier modifié : les corrections faites dans Melos gagnent (décision V7).

Un champ marqué dans `tracks.edited` garde sa valeur en base ; un champ jamais corrigé suit les
tags du fichier. Un album désaimé n’est pas réaimé par un import.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from conftest import FIXTURES
from melos import library, models
from melos.tags import write_m4a_tags


def _tag(path: Path, *, title: str, artist: str, album: str | None = None,
         track_no: int | None = None, disc_no: int | None = None, year: int | None = None) -> Path:
    write_m4a_tags(path, title=title, artist=artist, album=album,
                   album_artist=artist, track_no=track_no, year=year)
    if disc_no is not None:
        from mutagen.mp4 import MP4
        audio = MP4(str(path))
        audio.tags["disk"] = [(int(disc_no), 0)]
        audio.save()
    return path


def _folder(tmp_path: Path, titles, *, album: str | None = "Cime", artist: str = "PNL",
            year: int | None = 2019) -> Path:
    directory = tmp_path / "import"
    directory.mkdir(parents=True, exist_ok=True)
    for index, title in enumerate(titles, 1):
        path = directory / f"{index:02d} {title}.m4a"
        shutil.copy(FIXTURES / "tone-frag.m4a", path)
        _tag(path, title=title, artist=artist, album=album, track_no=index, year=year)
    return directory


def _touch_forward(path: Path) -> None:
    """Comme un autre outil qui réécrit les tags : la taille et la date changent."""
    stat = path.stat()
    os.utime(path, (stat.st_atime + 60, stat.st_mtime + 60))


def _track(app, track_id: int) -> dict:
    with app.db() as conn:
        row = conn.execute(
            "SELECT t.*, ar.name AS artist, al.title AS album FROM tracks t "
            "JOIN artists ar ON ar.id = t.artist_id LEFT JOIN albums al ON al.id = t.album_id "
            "WHERE t.id = ?", (track_id,)).fetchone()
        return dict(row)


def _ids_by_title(app) -> dict[str, int]:
    with app.db() as conn:
        return {row["title"]: int(row["id"]) for row in conn.execute(
            "SELECT id, title FROM tracks")}


def _album(app, title: str) -> dict | None:
    with app.db() as conn:
        row = conn.execute("SELECT * FROM albums WHERE title = ?", (title,)).fetchone()
        return dict(row) if row is not None else None


# ---------------------------------------------------------------- champs corrigés

def test_a_reimport_keeps_the_corrected_fields_and_fills_the_others(app, client, tmp_path):
    """Le fichier réécrit ne reprend pas ce que l’utilisateur a corrigé ; le reste suit les tags."""
    folder = _folder(tmp_path, ["Cime", "Brume"])
    first_path = folder / "01 Cime.m4a"
    second_path = folder / "02 Brume.m4a"
    assert library.import_folder(app, str(folder))["imported"] == 2
    ids = _ids_by_title(app)

    status, body = client.patch(f"/api/tracks/{ids['Cime']}", {
        "title": "Corrigé", "artist": "Autre Artiste", "album": "Album Corrigé",
        "year": 2001, "track_no": 7, "disc_no": 2,
    })
    assert status == 200
    assert body["edited"] == ["title", "artist", "album", "year", "track_no", "disc_no"]
    assert _track(app, ids["Cime"])["edited"] == (
        '["title", "artist", "album", "year", "track_no", "disc_no"]')

    # Un autre outil réécrit les deux fichiers, puis on réimporte le dossier.
    _tag(first_path, title="Cime", artist="PNL", album="Cime", track_no=1, year=2019)
    _tag(second_path, title="Brume II", artist="Autre Groupe", album="Autre Disque",
         track_no=9, disc_no=3, year=2024)
    _touch_forward(first_path)
    _touch_forward(second_path)

    result = library.import_folder(app, str(folder))
    assert result["updated"] == 2 and result["imported"] == 0

    corrected = _track(app, ids["Cime"])
    assert corrected["title"] == "Corrigé"
    assert corrected["artist"] == "Autre Artiste"
    assert corrected["album"] == "Album Corrigé"
    assert corrected["year"] == 2001
    assert corrected["track_no"] == 7 and corrected["disc_no"] == 2

    followed = _track(app, ids["Brume"])
    assert followed["title"] == "Brume II"
    assert followed["artist"] == "Autre Groupe"
    assert followed["album"] == "Autre Disque"
    assert followed["year"] == 2024
    assert followed["track_no"] == 9 and followed["disc_no"] == 3


def test_a_corrected_album_title_is_not_replaced_by_the_file(app, client, tmp_path):
    """Un titre déplacé dans un album corrigé y reste, et cet album garde son titre."""
    folder = _folder(tmp_path, ["Cime"])
    path = folder / "01 Cime.m4a"
    assert library.import_folder(app, str(folder))["imported"] == 1
    track_id = _ids_by_title(app)["Cime"]

    status, body = client.patch(f"/api/tracks/{track_id}", {"album": "Titre Corrigé"})
    assert status == 200 and body["track"]["album"] == "Titre Corrigé"
    assert body["edited"] == ["album"]

    _tag(path, title="Cime", artist="PNL", album="Cime", track_no=1, year=2019)
    _touch_forward(path)
    assert library.import_folder(app, str(folder))["updated"] == 1

    assert _track(app, track_id)["album"] == "Titre Corrigé"
    assert _album(app, "Titre Corrigé") is not None
    assert _album(app, "Cime") is None, "l’ancien album ne doit pas revenir"


def test_an_album_renamed_in_melos_keeps_its_title_and_its_tracks(app, client, tmp_path):
    """Corriger le titre d’un album vaut pour tous ses titres : le réimport ne les sépare pas."""
    folder = _folder(tmp_path, ["Cime", "Brume"])
    paths = [folder / "01 Cime.m4a", folder / "02 Brume.m4a"]
    assert library.import_folder(app, str(folder))["imported"] == 2
    ids = _ids_by_title(app)
    album_id = _track(app, ids["Cime"])["album_id"]

    status, body = client.patch(f"/api/albums/{album_id}", {"title": "Titre Corrigé"})
    assert status == 200 and body["album"]["title"] == "Titre Corrigé"
    with app.db() as conn:
        edited = [row["edited"] for row in conn.execute(
            "SELECT edited FROM tracks WHERE album_id = ? ORDER BY id", (album_id,))]
    assert edited == ['["album"]', '["album"]']

    for path in paths:
        _tag(path, title=path.stem[3:], artist="PNL", album="Cime", track_no=1, year=2019)
        _touch_forward(path)
    assert library.import_folder(app, str(folder))["updated"] == 2

    assert {row["album"] for row in (_track(app, ids["Cime"]), _track(app, ids["Brume"]))} \
        == {"Titre Corrigé"}
    assert _album(app, "Titre Corrigé") is not None and _album(app, "Cime") is None


def test_a_merge_is_not_undone_by_a_reimport(app, client, tmp_path):
    """Fusionner deux artistes est une correction : le fichier ne rend pas le titre à l’ancien."""
    folder = tmp_path / "import"
    folder.mkdir()
    kept = folder / "01 Cime.m4a"
    shutil.copy(FIXTURES / "tone-frag.m4a", kept)
    _tag(kept, title="Cime", artist="PNL")
    moved = folder / "02 Brume.m4a"
    shutil.copy(FIXTURES / "tone-frag.m4a", moved)
    _tag(moved, title="Brume", artist="PNL Officiel")
    assert library.import_folder(app, str(folder))["imported"] == 2
    ids = _ids_by_title(app)

    status, body = client.post(f"/api/artists/{_artist_id(app, 'PNL Officiel')}/merge",
                               {"into": _artist_id(app, "PNL")})
    assert status == 200 and body["artist"]["name"] == "PNL"

    _tag(moved, title="Brume", artist="PNL Officiel")
    _touch_forward(moved)
    assert library.import_folder(app, str(folder))["updated"] == 1

    assert _track(app, ids["Brume"])["artist"] == "PNL"


def _artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()["id"])


# ---------------------------------------------------------------- albums aimés

def test_a_disliked_album_is_not_liked_again_by_a_reimport(app, client, tmp_path):
    folder = _folder(tmp_path, ["Cime"])
    path = folder / "01 Cime.m4a"
    assert library.import_folder(app, str(folder))["imported"] == 1
    track_id = _ids_by_title(app)["Cime"]
    album_id = _track(app, track_id)["album_id"]
    assert _album(app, "Cime")["liked"] == 1

    status, body = client.post(f"/api/albums/{album_id}/like", {"liked": False})
    assert status == 200 and body["album"]["liked"] is False
    liked_at = _album(app, "Cime")["liked_at"]

    _tag(path, title="Cime", artist="PNL", album="Cime", track_no=1, year=2019)
    _touch_forward(path)
    assert library.import_folder(app, str(folder))["updated"] == 1

    album = _album(app, "Cime")
    assert album["liked"] == 0, "un album désaimé ne revient pas aimé par un réimport"
    assert album["liked_at"] == liked_at, "la date du dernier like est conservée"


class _Catalogue:
    """Un catalogue minimal : un album, sa fiche, ses positions."""

    enabled = True

    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.searches: list[str] = []

    def search_album(self, query: str, limit: int = 8) -> list[dict]:
        self.searches.append(query)
        return [{"id": self.payload["id"], "title": self.payload["title"],
                 "artist": self.payload["artist"]}]

    def album(self, deezer_id: int) -> dict | None:
        return dict(self.payload) if int(deezer_id) == int(self.payload["id"]) else None


def test_importing_to_the_catalogue_does_not_relike_a_disliked_album(app, client, tmp_path):
    folder = _folder(tmp_path, ["Cime", "Brume", "Aube"], album="Cime")
    paths = sorted(folder.glob("*.m4a"))
    assert library.import_folder(app, str(folder))["imported"] == 3
    album_id = _track(app, _ids_by_title(app)["Cime"])["album_id"]
    client.post(f"/api/albums/{album_id}/like", {"liked": False})
    liked_at = _album(app, "Cime")["liked_at"]

    for path in paths:                       # même contenu, autre date : l’import les relit
        _touch_forward(path)
    app.config.network = True
    app.deezer = _Catalogue({
        "id": 42_424, "title": "Cime", "artist": "PNL", "release_date": "2019-04-05",
        "cover": None,
        "tracks": [{"title": title, "track_position": index, "disk_number": 1}
                   for index, title in enumerate(("Cime", "Brume", "Aube"), 1)],
    })

    result = library.import_folder(app, str(folder))

    assert result["updated"] == 3 and result["matched"] == 1
    album = _album(app, "Cime")
    assert album["deezer_id"] == 42_424, "le chemin du catalogue doit avoir tourné"
    assert album["liked"] == 0, "un album désaimé le reste après l’import au catalogue"
    assert album["liked_at"] == liked_at
