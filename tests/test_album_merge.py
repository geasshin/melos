"""C-50 : un titre d’invité ne coupe plus un disque en deux albums.

Cas relevé le 16 décembre 2026 sur la vraie bibliothèque (quatre disques), rejoué ici avec des
noms fictifs (dépôt public) : un album de douze titres sous son artiste, et un titre d’invité du
même disque rangé dans un second album, sous l’invité.
"""
from __future__ import annotations

import itertools
from pathlib import Path

from conftest import add_track
from melos import album_merge, downloader, library
from melos.models import name_key

_N = itertools.count()


class Catalogue:
    enabled = True

    def __init__(self, fiche: dict | None, search: list | None = None) -> None:
        self.fiche = fiche
        self.search = search or []
        self.calls = 0

    def album(self, album_id):
        self.calls += 1
        return dict(self.fiche) if self.fiche and int(album_id) == self.fiche["id"] else None

    def search_album(self, query, limit=8):
        return [dict(r) for r in self.search]


def _fiche(titles, artist="Maison Bleue", contributors=None) -> dict:
    return {"id": 900, "title": "Saison Grise", "artist": artist, "artist_id": 1,
            "contributors": contributors or [{"id": 1, "name": artist}],
            "tracks": [{"id": i, "title": t, "isrc": f"FR{i:04d}"} for i, t in enumerate(titles, 1)]}


def _track(app, tmp_path: Path, title: str, artist: str, album: str, **kw) -> int:
    return add_track(app, tmp_path / f"m{next(_N)}.m4a", title, artist, album, source="album", **kw)


def _albums(app) -> dict[str, tuple[int, int]]:
    with app.db() as conn:
        rows = conn.execute("SELECT ar.name, al.id, (SELECT COUNT(*) FROM tracks t WHERE t.album_id = al.id) "
                            "FROM albums al JOIN artists ar ON ar.id = al.artist_id "
                            "WHERE al.title_key = 'saison grise'").fetchall()
    return {r[0]: (r[1], r[2]) for r in rows}


def _split(app, tmp_path) -> dict:
    for title in ("Aube", "Brume", "Cime"):
        _track(app, tmp_path, title, "Maison Bleue", "Saison Grise")
    guest = _track(app, tmp_path, "Dune (Interlude)", "Invité Clair", "Saison Grise")
    with app.db() as conn:
        conn.execute("UPDATE albums SET liked = 1 WHERE artist_id = (SELECT id FROM artists WHERE name = 'Invité Clair')")
        conn.execute("UPDATE tracks SET liked = 1")
        paths = dict(conn.execute("SELECT id, path FROM tracks").fetchall())
    assert set(_albums(app)) == {"Maison Bleue", "Invité Clair"}  # l’état de départ est bien coupé
    return {"guest": guest, "paths": paths}


def test_the_guest_title_joins_the_main_album(app, tmp_path):
    state = _split(app, tmp_path)
    fake = Catalogue(_fiche(["Aube", "Brume", "Dune (Interlude)", "Cime"]),
                     search=[{"id": 900, "title": "Saison Grise", "artist": {"name": "Maison Bleue"}}])

    assert album_merge.merge_split(app, client=fake) == {"albums": 1, "tracks": 1}
    albums = _albums(app)
    assert list(albums) == ["Maison Bleue"] and albums["Maison Bleue"][1] == 4
    with app.db() as conn:
        # Aucun fichier ne bouge ; le titre garde son artiste ; l’album principal hérite du like.
        assert dict(conn.execute("SELECT id, path FROM tracks").fetchall()) == state["paths"]
        row = conn.execute("SELECT ar.name FROM tracks t JOIN artists ar ON ar.id = t.artist_id WHERE t.id = ?",
                           (state["guest"],)).fetchone()
        assert row[0] == "Invité Clair"
        main = conn.execute("SELECT liked, deezer_id FROM albums WHERE title_key = 'saison grise'").fetchone()
        assert main["liked"] == 1 and main["deezer_id"] == 900
        guest_artist = conn.execute("SELECT id FROM artists WHERE name = 'Invité Clair'").fetchone()[0]
    # La fiche de l’invité montre toujours son titre.
    assert library.list_tracks(app, artist_id=guest_artist)["total"] == 1
    # Une seconde passe n’a plus rien à faire.
    assert album_merge.merge_split(app, client=fake) == {"albums": 0, "tracks": 0}


def test_an_album_whose_titles_are_not_on_the_disc_stays_apart(app, tmp_path):
    """Deux « Saison Grise » de deux artistes : rien ne se touche sans la tracklist."""
    _split(app, tmp_path)
    fake = Catalogue(_fiche(["Aube", "Brume", "Cime"]),
                     search=[{"id": 900, "title": "Saison Grise", "artist": {"name": "Maison Bleue"}}])
    assert album_merge.merge_split(app, client=fake) == {"albums": 0, "tracks": 0}
    assert set(_albums(app)) == {"Maison Bleue", "Invité Clair"}


def test_the_owner_is_the_disc_artist_even_with_fewer_titles(app, tmp_path):
    """Pendant un lot d’album, l’invité peut arriver le premier : le disque reste à son artiste."""
    _track(app, tmp_path, "Aube", "Maison Bleue", "Saison Grise")
    _track(app, tmp_path, "Dune (Interlude)", "Invité Clair", "Saison Grise")
    _track(app, tmp_path, "Brume", "Invité Clair", "Saison Grise")
    fake = Catalogue(_fiche(["Aube", "Brume", "Dune (Interlude)"]),
                     search=[{"id": 900, "title": "Saison Grise", "artist": {"name": "Maison Bleue"}}])
    album_merge.merge_split(app, client=fake)
    albums = _albums(app)
    assert list(albums) == ["Maison Bleue"] and albums["Maison Bleue"][1] == 3


def test_no_owner_in_the_library_means_no_move(app, tmp_path):
    _split(app, tmp_path)
    fake = Catalogue(_fiche(["Aube", "Brume", "Dune (Interlude)", "Cime"], artist="Quelqu’un d’autre"),
                     search=[{"id": 900, "title": "Saison Grise", "artist": {"name": "Maison Bleue"}}])
    assert album_merge.merge_split(app, client=fake) == {"albums": 0, "tracks": 0}


def test_a_silent_catalogue_moves_nothing(app, tmp_path):
    _split(app, tmp_path)

    class Down(Catalogue):
        def search_album(self, query, limit=8):
            raise OSError("réseau coupé")

    assert album_merge.merge_split(app, client=Down(None)) == {"albums": 0, "tracks": 0}
    assert set(_albums(app)) == {"Maison Bleue", "Invité Clair"}


def test_the_downloader_merges_right_after_storing(app, tmp_path):
    """Le titre d’un disque déjà coupé déclenche la passe pour ce seul disque."""
    _split(app, tmp_path)
    fake = Catalogue(_fiche(["Aube", "Brume", "Dune (Interlude)", "Cime"]),
                     search=[{"id": 900, "title": "Saison Grise", "artist": {"name": "Maison Bleue"}}])
    app.deezer = fake
    downloader._merge_guest_album(app, {"id": 1, "album": "Saison Grise"})
    assert list(_albums(app)) == ["Maison Bleue"]
    # Un album qui n’existe qu’une fois ne coûte aucun appel.
    fake.calls = 0
    downloader._merge_guest_album(app, {"id": 2, "album": "Autre Disque"})
    assert fake.calls == 0
    assert name_key("Saison Grise") == "saison grise"
