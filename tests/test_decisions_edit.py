"""Décisions d’Aurélien du 7 décembre sur les corrections de données (V2, V3, V6, V13).

Chaque section fige la règle choisie, pas seulement le défaut constaté :

- V2 : l’aperçu de fusion dit si l’artiste absorbé est suivi et combien de sorties du Radar la
  fusion effacerait, avant que l’écran ne valide ;
- V3 : corriger l’artiste d’un album ne réécrit que les titres qui portaient cet artiste ;
- V6 : deux albums homonymes ne se relient que si leurs listes de titres sont compatibles ;
- V13 : un artiste placé dans un mix personnalisé survit à la suppression de son dernier titre.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from conftest import FIXTURES, add_track
from melos import custom_mixes, db, library
from test_library import FakeCatalogue, _catalogue_payload, _tagged_folder


def _copy(directory: Path, name: str, source: str = "tone-a.m4a") -> Path:
    target = directory / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / source, target)
    return target


def _artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()[0])


def _like(app, artist_id: int, deezer_id: int) -> int:
    """Un artiste aimé, donc sous le Radar (schéma 16)."""
    with app.db() as conn:
        conn.execute("UPDATE artists SET liked = 1, liked_at = ?, deezer_id = ?, "
                     "radar_release_date = '2026-10-01' WHERE id = ?",
                     (db.now_iso(), deezer_id, artist_id))
    return artist_id


def _radar_release(app, artist_id: int, album_id: int, title: str) -> None:
    with app.db() as conn:
        conn.execute(
            "INSERT INTO radar_releases (deezer_album_id, artist_id, artist, title, release_date, "
            "record_type, queued_at) VALUES (?, ?, 'Ancien Nom', ?, '2026-11-01', 'album', ?)",
            (album_id, artist_id, title, db.now_iso()))


# ---------------------------------------------------------------- V2. aperçu de fusion

def _two_artists_one_album_title(app, tmp_path) -> tuple[int, int]:
    add_track(app, _copy(tmp_path, "a.m4a"), "Aube", "Ancien Nom", "Commun")
    add_track(app, _copy(tmp_path, "b.m4a"), "Brume", "Nouveau Nom", "Commun")
    return _artist_id(app, "Ancien Nom"), _artist_id(app, "Nouveau Nom")


def test_the_merge_preview_says_which_artist_is_liked(app, client, tmp_path):
    """Schéma 16 : la fusion n’efface plus aucun suivi. L’aperçu dit qui est aimé, et les sorties du
    Radar de l’absorbé passent à l’artiste gardé au lieu de disparaître."""
    old, new = _two_artists_one_album_title(app, tmp_path)
    _like(app, old, 111)
    _like(app, new, 444)
    _radar_release(app, old, 9001, "Première sortie")
    _radar_release(app, old, 9002, "Deuxième sortie")

    status, body = client.get(f"/api/artists/{old}/merge-preview?into={new}")

    assert status == 200
    assert body["liked"] == {"kept": True, "absorbed": True}
    assert "radar_releases" not in body and "followed" not in body
    # Les clés déjà lues par les autres écrans ne bougent pas.
    assert body["tracks"] == 1 and body["albums"] == 1 and body["conflicts"] == ["Commun"]

    status, _ = client.post(f"/api/artists/{old}/merge", {"into": new})
    assert status == 200
    with app.db() as conn:
        moved = [tuple(r) for r in conn.execute(
            "SELECT deezer_album_id, artist_id FROM radar_releases ORDER BY deezer_album_id")]
    assert moved == [(9001, new), (9002, new)], "aucune sortie repérée ne se perd dans la fusion"


def test_the_merge_preview_says_nothing_is_liked_when_nobody_is(app, client, tmp_path):
    old, new = _two_artists_one_album_title(app, tmp_path)

    status, body = client.get(f"/api/artists/{old}/merge-preview?into={new}")

    assert status == 200
    assert body["liked"] == {"kept": False, "absorbed": False}


def test_merging_a_liked_artist_makes_the_kept_one_liked(app, client, tmp_path):
    """Le cœur de l’absorbé passe à l’artiste gardé, avec sa date ; son repère du Radar ne suit que
    s’il vise le même artiste du catalogue, sinon il se repose au prochain passage."""
    old, new = _two_artists_one_album_title(app, tmp_path)
    _like(app, old, 111)
    _radar_release(app, old, 9001, "Première sortie")
    with app.db() as conn:
        liked_at = conn.execute("SELECT liked_at FROM artists WHERE id = ?", (old,)).fetchone()[0]
        conn.execute("UPDATE artists SET deezer_id = 444 WHERE id = ?", (new,))

    status, body = client.get(f"/api/artists/{old}/merge-preview?into={new}")
    assert body["liked"] == {"kept": False, "absorbed": True}
    status, body = client.post(f"/api/artists/{old}/merge", {"into": new})

    assert status == 200 and body["artist"]["liked"] is True
    with app.db() as conn:
        row = conn.execute("SELECT liked_at, deezer_id, radar_release_date FROM artists WHERE id = ?",
                           (new,)).fetchone()
        releases = conn.execute("SELECT artist_id FROM radar_releases").fetchall()
    assert row["liked_at"] == liked_at
    assert row["deezer_id"] == 444 and row["radar_release_date"] is None, \
        "un repère posé sur un autre artiste du catalogue ne se recopie pas"
    assert [r[0] for r in releases] == [new]


# ---------------------------------------------------------------- V3. artiste d’un album

def _compilation(app, tmp_path) -> tuple[int, dict[str, int]]:
    """Un album de trois titres : deux portés par l’artiste de l’album, un par un invité."""
    from melos import models

    with app.db() as conn:
        album_artist = models.upsert_artist(conn, "Artiste A")
        guest = models.upsert_artist(conn, "Artiste B feat. C")
        album = models.upsert_album(conn, "Compilation", album_artist)
        assert album is not None
        album_id = int(album)
        ids: dict[str, int] = {}
        rows = (("Un", album_artist, "Artiste A"), ("Deux", album_artist, "Artiste A"),
                ("Trois", guest, "Artiste B feat. C"))
        for index, (title, artist_id, credit) in enumerate(rows, 1):
            track_id, _ = models.save_track(conn, {
                "path": str(_copy(tmp_path, f"{index}.m4a")), "title": title,
                "artist_id": artist_id, "artist_credit": credit, "album_id": album_id})
            ids[title] = track_id
        return int(album_id), ids


def _tracks(app) -> dict[str, dict]:
    with app.db() as conn:
        rows = conn.execute(
            "SELECT t.title, t.artist_credit, ar.name AS artist FROM tracks t "
            "JOIN artists ar ON ar.id = t.artist_id").fetchall()
    return {row["title"]: dict(row) for row in rows}


def test_fixing_the_album_artist_leaves_the_guest_credits_alone(app, client, tmp_path):
    """Corriger l’artiste d’un album réécrivait l’interprète et le « feat. » de tous ses titres."""
    album_id, _ids = _compilation(app, tmp_path)

    status, body = client.patch(f"/api/albums/{album_id}", {"artist": "Various Artists"})

    assert status == 200 and body["album"]["artist"] == "Various Artists"
    tracks = _tracks(app)
    assert tracks["Un"]["artist"] == "Various Artists"
    assert tracks["Un"]["artist_credit"] == "Various Artists"
    assert tracks["Deux"]["artist"] == "Various Artists"
    assert tracks["Trois"]["artist"] == "Artiste B feat. C"
    assert tracks["Trois"]["artist_credit"] == "Artiste B feat. C"


def test_fixing_the_album_artist_keeps_a_featuring_on_one_of_its_tracks(app, client, tmp_path):
    """Un titre de l’artiste de l’album qui crédite un invité garde son « feat. »."""
    album_id, _ids = _compilation(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET artist_credit = 'Artiste A feat. D' WHERE title = 'Un'")

    status, _ = client.patch(f"/api/albums/{album_id}", {"artist": "Various Artists"})

    assert status == 200
    tracks = _tracks(app)
    assert tracks["Un"]["artist"] == "Various Artists"
    assert tracks["Un"]["artist_credit"] == "Artiste A feat. D"


# ---------------------------------------------------------------- V6. albums homonymes

def _rows(app, sql: str) -> list[dict]:
    with app.db() as conn:
        return [dict(row) for row in conn.execute(sql).fetchall()]


def _twelve(prefix: str, start: int = 1) -> list[str]:
    return [f"{prefix} {index}" for index in range(start, start + 12)]


def test_an_album_with_the_same_tracklist_matches():
    titles = ["Menace", "Autre temps", "Fin"]
    assert library.album_title_matches("Deux frères", "Deux frères", titles, list(titles))


def test_a_deluxe_edition_that_adds_three_tracks_still_matches():
    """L’ancienne liste est contenue dans la nouvelle : l’édition avec bonus reste le même album."""
    plain = ["Menace", "Autre temps", "Fin"]
    deluxe = plain + ["Bonus 1", "Bonus 2", "Bonus 3"]

    assert library.album_title_matches("Deux frères", "Deux frères (Deluxe)", plain, deluxe)
    # La casse, les accents et la ponctuation ne comptent pas dans les titres comparés.
    assert library.album_title_matches("Deux frères", "Deux frères", ["Menace", "Autre temps"],
                                       ["MENACE", "Autre temps."])


def test_a_homonym_album_with_another_tracklist_is_refused():
    """« Greatest Hits » et « Greatest Hits II » : même compte de pistes, autres morceaux."""
    assert not library.album_title_matches("Greatest Hits", "Greatest Hits II",
                                           _twelve("Rangement"), _twelve("Volume deux"))


def test_a_best_of_and_its_volume_two_are_not_the_same_album():
    best_of = _twelve("Best of", 1)
    best_of_two = _twelve("Best of volume deux", 1)
    assert not library.album_title_matches("Best Of", "Best Of Vol 2", best_of, best_of_two)


def test_an_import_does_not_join_the_sheet_of_a_homonym_album(app, monkeypatch, tmp_path):
    """L’import d’un « Greatest Hits II » prenait l’identifiant, la pochette et l’année d’un autre."""
    first = _tagged_folder(tmp_path / "un", ["Aube", "Brume", "Cime"], album="Greatest Hits")
    library.import_folder(app, str(first))                       # la bibliothèque, sans catalogue
    assert len(_rows(app, "SELECT id FROM albums")) == 1

    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(title="Greatest Hits",
                                                   tracks=["Aube", "Brume", "Cime"])])
    monkeypatch.setattr(library.covers, "save_remote_cover", lambda *a: ("catalogue.jpg", b"jpg"))
    second = _tagged_folder(tmp_path / "deux", ["Nuit", "Orage", "Vent"], album="Greatest Hits II")

    result = library.import_folder(app, str(second))

    assert result["imported"] == 3 and result["matched"] == 0
    albums = {row["title"]: row for row in _rows(app, "SELECT title, deezer_id FROM albums")}
    assert set(albums) == {"Greatest Hits", "Greatest Hits II"}
    assert albums["Greatest Hits II"]["deezer_id"] is None


def test_an_import_links_a_deluxe_edition_that_adds_tracks(app, monkeypatch, tmp_path):
    app.config.network = True
    app.deezer = FakeCatalogue([_catalogue_payload(
        title="Deux frères (Deluxe)",
        tracks=["Menace", "Autre temps", "Fin", "Bonus 1", "Bonus 2", "Bonus 3"])])
    monkeypatch.setattr(library.covers, "save_remote_cover", lambda *a: ("catalogue.jpg", b"jpg"))
    folder = _tagged_folder(tmp_path / "album", ["Menace", "Autre temps", "Fin"],
                            album="Deux frères")

    result = library.import_folder(app, str(folder))

    assert result["matched"] == 1
    album = _rows(app, "SELECT deezer_id FROM albums")[0]
    assert album["deezer_id"] == 11524812


# ---------------------------------------------------------------- V13. artiste d’un mix

def test_deleting_the_last_track_of_a_mix_artist_keeps_the_artist_and_the_mix(app, client,
                                                                             tmp_path):
    """Supprimer le dernier titre d’un artiste le retirait en silence de chaque mix personnalisé."""
    add_track(app, _copy(tmp_path, "a.m4a"), "Aube", "Artiste A", "Disque")
    add_track(app, _copy(tmp_path, "b.m4a"), "Brume", "Artiste B")
    add_track(app, _copy(tmp_path, "c.m4a"), "Cime", "Artiste C")
    in_mix = _artist_id(app, "Artiste A")
    outside = _artist_id(app, "Artiste C")
    mix = custom_mixes.create(app, "Mon mix", [in_mix, _artist_id(app, "Artiste B")])
    with app.db() as conn:
        track_a = int(conn.execute("SELECT id FROM tracks WHERE title = 'Aube'").fetchone()[0])
        track_c = int(conn.execute("SELECT id FROM tracks WHERE title = 'Cime'").fetchone()[0])

    status, _ = client.delete(f"/api/tracks/{track_a}")

    assert status == 200
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM artists WHERE id = ?",
                            (in_mix,)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM custom_mix_artists WHERE mix_id = ? AND artist_id = ?",
                            (mix["id"], in_mix)).fetchone()[0] == 1

    # Hors mix et hors suivi, l’artiste sans titre part comme avant.
    status, _ = client.delete(f"/api/tracks/{track_c}")

    assert status == 200
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM artists WHERE id = ?",
                            (outside,)).fetchone()[0] == 0
