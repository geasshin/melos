"""Export en M3U8 et CSV : le texte part en mémoire, en pièce jointe, sans rien écrire.

Chaque test travaille sur la bibliothèque jetable de conftest et sur de vrais fichiers
créés sous `tmp_path` : un morceau sans fichier doit disparaître du M3U, une virgule ou un
tiret dans un titre ne doit jamais casser une ligne.
"""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path

import pytest

from conftest import add_track
from melos import export, playlists


def file_track(app, folder: Path, name: str, title: str, artist: str = "Alpha", **extra) -> int:
    """A track whose file really exists, so it belongs in the M3U."""
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x00" * 16)
    return add_track(app, path, title, artist, **extra)


@pytest.fixture()
def library(app, tmp_path):
    """Three playable tracks, one missing file, one playlist with awkward punctuation."""
    music = tmp_path / "music"
    first = file_track(app, music, "01 Aube.m4a", "Aube", album="Premier Disque",
                       track_no=2, disc_no=1, duration=185.4, year=2024)
    second = file_track(app, music, "02 Brume.m4a", "Brume, suite", album="Premier Disque",
                        track_no=1, disc_no=1, duration=61.6, year=2024)
    third = file_track(app, music, "03 Cime.m4a", "Cime - reprise", album="Premier Disque",
                       track_no=1, disc_no=2, duration=240.0, year=2024)
    ghost = add_track(app, tmp_path / "disparu.m4a", "Disparu", "Alpha", album="Premier Disque",
                      track_no=9, disc_no=1, duration=10.0)
    with app.db() as conn:
        pid = playlists.create(conn, "Rock/Pop: les 80s ?", [first, ghost, second])
    return {"app": app, "playlist_id": pid, "ids": [first, second, third, ghost],
            "paths": [str(music / "01 Aube.m4a"), str(music / "02 Brume.m4a"), str(music / "03 Cime.m4a")]}


def lines_of(text: str) -> list[str]:
    return text.splitlines()


def album_id(app, title: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM albums WHERE title = ?", (title,)).fetchone()[0])


# ---------------------------------------------------------------- M3U8

def test_m3u_of_a_playlist_has_one_extinf_then_the_path_per_track(library):
    text = export.m3u(library["app"], "playlist", library["playlist_id"])

    lines = lines_of(text)
    assert lines[0] == "#EXTM3U"
    assert len(lines) == 1 + 2 * 2  # l’en-tête et deux morceaux jouables, le fichier disparu est sauté
    assert lines[1] == "#EXTINF:185,Alpha - Aube"
    assert lines[2] == library["paths"][0]
    assert lines[3] == "#EXTINF:62,Alpha - Brume, suite"
    assert lines[4] == library["paths"][1]
    assert all(os.path.isabs(line) for line in lines[2::2])
    assert "disparu" not in text


def test_a_comma_or_a_dash_in_the_title_stays_inside_one_line(library):
    text = export.m3u(library["app"], "tracks", [library["ids"][1], library["ids"][2]])

    lines = lines_of(text)
    assert lines[1] == "#EXTINF:62,Alpha - Brume, suite"
    assert lines[3] == "#EXTINF:240,Alpha - Cime - reprise"
    assert len(lines) == 5
    # la durée reste le premier champ après #EXTINF:, même quand le titre contient une virgule
    assert lines[1].split(",")[0] == "#EXTINF:62"


def test_a_line_break_in_metadata_cannot_break_the_file(library, tmp_path):
    app = library["app"]
    track = file_track(app, tmp_path / "music", "04 Odds.m4a", "Titre\nsur deux lignes")
    text = export.m3u(app, "tracks", [track])

    path = str((tmp_path / "music" / "04 Odds.m4a").resolve())
    assert lines_of(text) == ["#EXTM3U", "#EXTINF:3,Alpha - Titre sur deux lignes", path]


def test_an_empty_playlist_still_renders_the_header(app):
    with app.db() as conn:
        pid = playlists.create(conn, "Vide", [])

    assert export.m3u(app, "playlist", pid) == "#EXTM3U\n"


def test_an_album_is_ordered_by_disc_then_track(library):
    app = library["app"]
    text = export.m3u(app, "album", album_id(app, "Premier Disque"))

    lines = lines_of(text)
    # disque 1 : piste 1 (Brume), piste 2 (Aube) ; puis disque 2 : piste 1 (Cime).
    # Le morceau dont le fichier a disparu est sauté, sans décaler les autres.
    assert lines[2::2] == [library["paths"][1], library["paths"][0], library["paths"][2]]
    assert lines[1] == "#EXTINF:62,Alpha - Brume, suite"


def test_unknown_playlist_and_album_are_french_404(app):
    with pytest.raises(Exception) as playlist_error:
        export.m3u(app, "playlist", 9999)
    assert getattr(playlist_error.value, "status", None) == 404
    assert playlist_error.value.message == "Playlist introuvable."

    with pytest.raises(Exception) as album_error:
        export.m3u(app, "album", 9999)
    assert getattr(album_error.value, "status", None) == 404
    assert album_error.value.message == "Album introuvable."


# ---------------------------------------------------------------- CSV

def test_csv_playlist_writes_one_row_per_track_with_six_columns(library):
    text = export.csv_playlist(library["app"], library["playlist_id"])

    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 3  # une ligne par morceau, y compris celui dont le fichier a disparu
    assert rows[0][:5] == ["Aube", "Alpha", "Premier Disque", "2024", "185"]
    assert rows[0][5] == library["paths"][0]
    assert rows[1][0] == "Disparu" and rows[1][5].endswith("disparu.m4a")
    assert rows[2][0] == "Brume, suite"


def test_csv_quotes_commas_instead_of_splitting_the_row(library):
    text = export.csv_playlist(library["app"], library["playlist_id"])

    assert '"Brume, suite"' in text
    assert text.count("\r\n") == 3


# ---------------------------------------------------------------- noms et en-têtes

def test_file_names_are_clean_and_bounded():
    assert export.filename("Rock/Pop: les 80s ?", ".m3u8") == "Rock Pop les 80s.m3u8"
    assert export.filename("  ..  ", ".csv") == "melos-export.csv"
    assert export.filename("x" * 200, ".csv").endswith(".csv")
    assert len(export.filename("x" * 200, ".csv")) == export.MAX_FILENAME + len(".csv")


def test_content_disposition_keeps_an_ascii_fallback_and_the_real_name():
    header = export.content_disposition("Café crème.m3u8")

    assert header.startswith('attachment; filename="Cafe creme.m3u8"')
    assert "filename*=UTF-8''Caf%C3%A9%20cr%C3%A8me.m3u8" in header


# ---------------------------------------------------------------- routes

def test_route_serves_the_playlist_m3u_as_an_attachment(client, library):
    status, headers, body = client.get(f"/api/playlists/{library['playlist_id']}/export.m3u", raw=True)

    assert status == 200
    assert headers["content-type"] == export.M3U_TYPE
    assert headers["content-disposition"].startswith("attachment;")
    assert 'filename="Rock Pop les 80s.m3u8"' in headers["content-disposition"]
    text = body.decode("utf-8")
    assert text.startswith("#EXTM3U\n")
    assert library["paths"][0] in text
    assert headers["cache-control"] == "no-store"


def test_route_serves_the_playlist_csv_as_an_attachment(client, library):
    status, headers, body = client.get(f"/api/playlists/{library['playlist_id']}/export.csv", raw=True)

    assert status == 200
    assert headers["content-type"] == export.CSV_TYPE
    assert 'filename="Rock Pop les 80s.csv"' in headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(body.decode("utf-8"))))
    assert [row[0] for row in rows] == ["Aube", "Disparu", "Brume, suite"]


def test_route_serves_the_album_m3u(client, library):
    app = library["app"]
    status, headers, body = client.get(f"/api/albums/{album_id(app, 'Premier Disque')}/export.m3u", raw=True)

    assert status == 200
    assert headers["content-type"] == export.M3U_TYPE
    assert 'filename="Alpha - Premier Disque.m3u8"' in headers["content-disposition"]
    text = body.decode("utf-8")
    assert text.splitlines()[1] == "#EXTINF:62,Alpha - Brume, suite"


def test_route_answers_404_in_french_for_an_unknown_playlist(client):
    status, payload = client.get("/api/playlists/424242/export.m3u")

    assert status == 404
    assert payload["error"]["message"] == "Playlist introuvable."
    assert payload["error"]["code"] == "playlist_not_found"


def test_route_answers_404_in_french_for_an_unknown_album(client):
    status, payload = client.get("/api/albums/424242/export.m3u")

    assert status == 404
    assert payload["error"]["message"] == "Album introuvable."
    assert payload["error"]["code"] == "album_not_found"
