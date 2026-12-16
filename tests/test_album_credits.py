"""C-49 : les artistes principaux d’un album comptent pour chacun d’eux (schéma 20).

Le cas relevé le 15 décembre 2026 (détail dans docs/ROADMAP.md, C-49) : un album a deux artistes
principaux au catalogue, son réalisateur et un rappeur, mais tous ses titres sont crédités au
réalisateur, donc la bibliothèque range l’album sous lui. Avant le schéma 20, la discographie du
rappeur ne reconnaissait pas l’album, et ses titres échappaient à la recherche, au filtre par
artiste et au compteur de sa fiche. Les noms ci-dessous sont fictifs (dépôt public).
"""
from __future__ import annotations

import itertools
import sqlite3
from pathlib import Path

from conftest import add_track
from melos import credits, db, follows, library
from melos.models import name_key

_N = itertools.count()

HOLO_DZ, HUNT_DZ, REPLICA_DZ = 7001, 7002, 7100


def _replica_fiche(contributors=((HOLO_DZ, "Atelier Lo’"), (HUNT_DZ, "Nadir Sept"))) -> dict:
    """La fiche d’album telle que `DeezerClient.album` la rend (forme normalisée)."""
    return {"id": REPLICA_DZ, "title": "COPIE 2", "artist": "Atelier Lo’", "artist_id": HOLO_DZ,
            "contributors": [{"id": i, "name": n} for i, n in contributors],
            "release_date": "2024-05-17", "record_type": "album", "cover": None, "nb_tracks": 3,
            "tracks": []}


class Catalogue:
    """Ce que les trois chemins lisent du catalogue ; compte les fiches demandées."""

    def __init__(self, fiches: dict[int, dict] | None = None, search: dict[str, list] | None = None,
                 discos: dict[int, list] | None = None, fail: bool = False) -> None:
        self.fiches = fiches or {}
        self.search = search or {}
        self.discos = discos or {}
        self.fail = fail
        self.album_calls: list[int] = []
        self.enabled = True

    def search_artist(self, name, limit=5):
        return [{"id": HUNT_DZ, "name": "Nadir Sept", "nb_fan": 10},
                {"id": HOLO_DZ, "name": "Atelier Lo’", "nb_fan": 10}]

    def artist_albums(self, deezer_id, limit=100, max_albums=None):
        return [dict(a) for a in self.discos.get(deezer_id, [])]

    def album(self, album_id):
        self.album_calls.append(int(album_id))
        if self.fail:
            raise OSError("réseau coupé")
        fiche = self.fiches.get(int(album_id))
        return dict(fiche) if fiche else None

    def search_album(self, query, limit=8):
        if self.fail:
            raise OSError("réseau coupé")
        return [dict(r) for r in self.search.get(name_key(query), [])]


def _track(app, tmp_path: Path, title: str, artist: str, album: str | None) -> int:
    return add_track(app, tmp_path / f"t{next(_N)}.m4a", title, artist, album, source="search", liked=1)


def _library(app, tmp_path: Path) -> dict[str, int]:
    """Nadir Sept a son propre album (deux titres), COPIE 2 est rangé sous Atelier Lo’ (trois)."""
    for title in ("Bruit", "Machine"):
        _track(app, tmp_path, title, "Nadir Sept", "LE BRUIT DES MACHINES")
    for title in ("Bande", "Copie44", "Le temps et moi"):
        _track(app, tmp_path, title, "Atelier Lo’", "COPIE 2")
    with app.db() as conn:
        # `save_track` ne garde que ses colonnes : le like se pose ici, explicitement.
        conn.execute("UPDATE tracks SET liked = 1")
        conn.execute("UPDATE albums SET liked = 1")
        ids = {r["name_key"]: int(r["id"]) for r in conn.execute("SELECT id, name_key FROM artists")}
        replica = int(conn.execute("SELECT id FROM albums WHERE title = 'COPIE 2'").fetchone()[0])
        conn.execute("UPDATE artists SET deezer_id = ? WHERE id = ?", (HUNT_DZ, ids["nadir sept"]))
        conn.execute("UPDATE artists SET deezer_id = ? WHERE id = ?", (HOLO_DZ, ids[name_key("Atelier Lo’")]))
        assert conn.execute("SELECT COUNT(*) FROM tracks WHERE liked = 1").fetchone()[0] == 5
    return {"nadir sept": ids["nadir sept"], "holo": ids[name_key("Atelier Lo’")], "replica": replica}


def _credit(app, album_id: int) -> None:
    with app.db() as conn:
        credits.save(conn, album_id, _replica_fiche())


# ---------------------------------------------------------------- les titres d’un artiste

def test_without_credits_the_second_artist_only_has_his_own_titles(app, tmp_path):
    """L’état d’avant, gardé comme repère : sans crédit, rien ne relie COPIE 2 à Nadir Sept."""
    ids = _library(app, tmp_path)
    assert library.list_tracks(app, artist_id=ids["nadir sept"])["total"] == 2
    assert library.list_tracks(app, q="Nadir")["total"] == 2


def test_credited_album_counts_for_every_main_artist(app, tmp_path, client):
    ids = _library(app, tmp_path)
    _credit(app, ids["replica"])

    # Le filtre par artiste (la bibliothèque filtrée, le compteur de la fiche) : 2 + 3.
    status, body = client.get(f"/api/tracks?artist={ids['nadir sept']}&sort=plays&limit=24")
    assert status == 200 and body["total"] == 5
    assert {t["title"] for t in body["items"]} >= {"Bande", "Copie44", "Le temps et moi"}
    # Atelier Lo’ garde ses trois titres, et rien de Nadir Sept.
    assert library.list_tracks(app, artist_id=ids["holo"])["total"] == 3

    # La recherche : le nom du second artiste trouve les titres de l’album.
    status, body = client.get("/api/tracks?q=Nadir")
    assert status == 200 and body["total"] == 5
    # La page Recherche (`/api/search/local`) : titres, et l’album dans les albums.
    status, body = client.get("/api/search/local?q=nadir")
    assert status == 200 and {t["title"] for t in body["tracks"]} == {
        "Bruit", "Machine", "Bande", "Copie44", "Le temps et moi"}
    assert {a["title"] for a in body["albums"]} == {"LE BRUIT DES MACHINES", "COPIE 2"}
    # Recherche restreinte à l’artiste : le même chemin plein texte.
    assert library.list_tracks(app, q="bande", artist_id=ids["nadir sept"])["total"] == 1

    # La fiche : compteur et albums de la bibliothèque.
    detail = library.artist_detail(app, ids["nadir sept"])
    assert detail["track_count"] == 5
    assert {a["title"] for a in detail["albums"]} == {"LE BRUIT DES MACHINES", "COPIE 2"}
    assert {t["title"] for t in detail["top_tracks"]} >= {"Bande"}

    # Bibliothèque › Artistes : le même compte, l’album dans les deux fiches.
    artists = {a["name"]: a for a in library.list_artists(app)["items"]}
    assert artists["Nadir Sept"]["track_count"] == 5
    assert artists["Atelier Lo’"]["track_count"] == 3


def test_a_credit_matches_by_name_when_the_artist_has_no_catalogue_id(app, tmp_path):
    ids = _library(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE artists SET deezer_id = NULL")
    _credit(app, ids["replica"])
    assert library.list_tracks(app, artist_id=ids["nadir sept"])["total"] == 5


def test_removing_the_credits_takes_the_titles_back(app, tmp_path):
    ids = _library(app, tmp_path)
    _credit(app, ids["replica"])
    with app.db() as conn:
        credits.save(conn, ids["replica"], _replica_fiche(contributors=((HOLO_DZ, "Atelier Lo’"),)))
    assert library.list_tracks(app, artist_id=ids["nadir sept"])["total"] == 2
    assert library.list_tracks(app, q="Nadir")["total"] == 2


def test_a_mute_fiche_keeps_what_was_known(app, tmp_path):
    ids = _library(app, tmp_path)
    _credit(app, ids["replica"])
    with app.db() as conn:
        assert credits.save(conn, ids["replica"], {"id": 1, "title": "COPIE 2", "contributors": []}) == 0
        assert len(credits.credits_of(conn, ids["replica"])) == 2


def test_deleting_the_album_deletes_its_credits(app, tmp_path):
    ids = _library(app, tmp_path)
    _credit(app, ids["replica"])
    with app.db() as conn:
        conn.execute("DELETE FROM albums WHERE id = ?", (ids["replica"],))
        assert conn.execute("SELECT COUNT(*) FROM album_credits").fetchone()[0] == 0


def test_an_artist_mix_takes_the_credited_album(app, tmp_path):
    from melos import custom_mixes
    ids = _library(app, tmp_path)
    _credit(app, ids["replica"])
    with app.db() as conn:
        conn.execute("INSERT INTO custom_mixes (id, name, created_at) VALUES (1, 'Rap', '2026-12-16T00:00:00Z')")
        conn.execute("INSERT INTO custom_mix_artists (mix_id, artist_id) VALUES (1, ?)", (ids["nadir sept"],))
        picked = custom_mixes._selection(conn, 1, "2026-12-16")
    assert len(picked) == 5


# ---------------------------------------------------------------- la discographie

def _disco_app(app, ids, **kw) -> Catalogue:
    fake = Catalogue(discos={HUNT_DZ: [{"id": REPLICA_DZ, "title": "COPIE 2", "release_date": "2024-05-17",
                                        "record_type": "album", "nb_tracks": 11},
                                       {"id": 1, "title": "LE BRUIT DES MACHINES",
                                        "release_date": "2023-01-01", "record_type": "album"}]}, **kw)
    app.deezer = fake
    return fake


def test_discography_recognises_an_album_filed_under_its_other_artist(app, tmp_path):
    ids = _library(app, tmp_path)
    fake = _disco_app(app, ids, fiches={REPLICA_DZ: _replica_fiche()})

    items = {i["title"]: i for i in follows.discography(app, ids["nadir sept"])["items"]}
    assert items["COPIE 2"]["in_library"] is True and items["COPIE 2"]["album_id"] == ids["replica"]
    assert items["LE BRUIT DES MACHINES"]["in_library"] is True
    # La fiche lue a laissé ses crédits : la visite suivante n’a plus rien à vérifier.
    assert fake.album_calls == [REPLICA_DZ]
    assert library.list_tracks(app, artist_id=ids["nadir sept"])["total"] == 5
    fake.album_calls.clear()
    follows.discography(app, ids["nadir sept"])
    assert fake.album_calls == []


def test_a_same_title_by_someone_else_is_not_recognised(app, tmp_path):
    """Un titre égal ne suffit pas : la fiche doit nommer l’artiste de l’album local."""
    ids = _library(app, tmp_path)
    stranger = _replica_fiche(contributors=((99, "Quelqu’un d’autre"), (HUNT_DZ, "Nadir Sept")))
    _disco_app(app, ids, fiches={REPLICA_DZ: stranger})

    items = {i["title"]: i for i in follows.discography(app, ids["nadir sept"])["items"]}
    assert items["COPIE 2"]["in_library"] is False and items["COPIE 2"]["album_id"] is None
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM album_credits").fetchone()[0] == 0


def test_a_silent_catalogue_leaves_the_tile_as_it_was(app, tmp_path):
    ids = _library(app, tmp_path)
    fake = _disco_app(app, ids)
    fake.album = lambda album_id: (_ for _ in ()).throw(OSError("muet"))
    items = {i["title"]: i for i in follows.discography(app, ids["nadir sept"])["items"]}
    assert items["COPIE 2"]["in_library"] is False


# ---------------------------------------------------------------- la tâche de fond

def test_sweep_reads_unchecked_albums_and_retains_the_match(app, tmp_path):
    ids = _library(app, tmp_path)
    fake = Catalogue(fiches={REPLICA_DZ: _replica_fiche()},
                     search={name_key("Atelier Lo’ COPIE 2"): [
                         {"id": REPLICA_DZ, "title": "COPIE 2", "artist": {"name": "Atelier Lo’"}}]})
    result = credits.sweep(app, limit=10, client=fake)
    assert result == {"checked": 2, "found": 1}
    with app.db() as conn:
        row = conn.execute("SELECT deezer_id, credits_checked_at FROM albums WHERE id = ?",
                           (ids["replica"],)).fetchone()
        assert row["deezer_id"] == REPLICA_DZ and row["credits_checked_at"]
        # L’album introuvable est daté aussi : il n’est pas recherché à chaque minute.
        assert conn.execute("SELECT COUNT(*) FROM albums WHERE credits_checked_at IS NULL").fetchone()[0] == 0
    assert library.list_tracks(app, artist_id=ids["nadir sept"])["total"] == 5
    assert credits.sweep(app, limit=10, client=fake) == {"checked": 0, "found": 0}


def test_sweep_stops_on_a_network_failure_without_dating_anything(app, tmp_path):
    _library(app, tmp_path)
    with app.db() as conn:  # deux albums déjà rapprochés : chacun appellerait la fiche
        conn.execute("UPDATE albums SET deezer_id = 7000 + id")
    down = Catalogue(fail=True)
    assert credits.sweep(app, limit=10, client=down) == {"checked": 0, "found": 0}
    # Le premier silence arrête le passage : le catalogue n’est pas sollicité album après album.
    assert len(down.album_calls) == 1
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM albums WHERE credits_checked_at IS NULL").fetchone()[0] == 2


# ---------------------------------------------------------------- la fiche du catalogue

def test_catalogue_page_points_to_the_album_artist_and_keeps_the_credits(app, tmp_path, client):
    ids = _library(app, tmp_path)
    fiche = _replica_fiche()
    fiche["tracks"] = [{"id": n, "title": t, "artist": "Atelier Lo’", "isrc": None, "duration": 180}
                       for n, t in enumerate(("Bande", "Copie44", "Le temps et moi"), 1)]

    class Client:
        enabled = True

        def album(self, album_id):
            return dict(fiche)

    app.deezer = Client()
    status, body = client.get(f"/api/deezer/albums/{REPLICA_DZ}")
    assert status == 200
    album = body["album"]
    assert album["library_album_id"] == ids["replica"] and album["liked"] is True
    assert album["local_artist_id"] == ids["holo"]
    assert [c["name"] for c in album["contributors"]] == ["Atelier Lo’", "Nadir Sept"]
    assert library.list_tracks(app, artist_id=ids["nadir sept"])["total"] == 5


# ---------------------------------------------------------------- une base migrée

def test_a_migrated_base_indexes_credit_names(tmp_path):
    """Les déclencheurs de l’index changent de corps au schéma 20 : une base d’avant doit recevoir
    les nouveaux, sinon un crédit écrit ensuite n’entre jamais dans la recherche."""
    schemas = Path(__file__).resolve().parent / "fixtures" / "schemas"
    path = tmp_path / "v19.db"
    conn = sqlite3.connect(path)
    conn.executescript((schemas / "v19.sql").read_text(encoding="utf-8"))
    conn.execute("PRAGMA user_version = 19")
    conn.execute("INSERT INTO artists (id, name, name_key, created_at) VALUES (1, 'Atelier Lo’', 'atelier lo', 'x')")
    conn.execute("INSERT INTO albums (id, title, title_key, artist_id, created_at) VALUES (1, 'COPIE 2', 'copie 2', 1, 'x')")
    conn.execute("INSERT INTO tracks (id, title, artist_id, album_id, path, source, added_at, liked) "
                 "VALUES (1, 'Bande', 1, 1, '/x/bande.m4a', 'search', 'x', 1)")
    conn.commit()
    conn.close()

    db.init(path)
    with db.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        credits.save(conn, 1, _replica_fiche())
        hits = conn.execute("SELECT rowid FROM tracks_fts WHERE tracks_fts MATCH '\"nadir\"*'").fetchall()
        assert [h[0] for h in hits] == [1]
        # Renommer l’artiste garde le crédit dans la ligne d’index.
        conn.execute("UPDATE artists SET name = 'Atelier' WHERE id = 1")
        hits = conn.execute("SELECT rowid FROM tracks_fts WHERE tracks_fts MATCH '\"nadir\"*'").fetchall()
        assert [h[0] for h in hits] == [1]
