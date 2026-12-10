"""La liste « Importés » : une entrée système, remplie par les fichiers venus d’un import.

Décision d’Aurélien du 10 décembre 2026 : une entrée à part, comme une liste système, alimentée
toute seule par les titres venus d’un import, en lecture seule, qui ne liste pas les titres
retirés. Elle ne s’affiche que quand elle a quelque chose à montrer.
"""
from __future__ import annotations

import pytest

from melos import playlists
from melos.http import HttpError

from conftest import add_track


def _imports_id(conn) -> int:
    return int(conn.execute("SELECT id FROM playlists WHERE kind = 'imports'").fetchone()["id"])


def test_imports_list_exists_but_hides_when_empty(app, tmp_path):
    """La ligne système naît avec la base et reste invisible tant qu’aucun fichier n’est importé."""
    with app.db() as conn:
        pid = _imports_id(conn)
        name = conn.execute("SELECT name FROM playlists WHERE id = ?", (pid,)).fetchone()["name"]
        assert name == "Importés"
        assert all(p["kind"] != "imports" for p in playlists.list_playlists(conn))

    add_track(app, tmp_path / "aube.m4a", "Aube", "Les Fixtures")
    with app.db() as conn:
        entry = [p for p in playlists.list_playlists(conn) if p["kind"] == "imports"]
    assert entry, "un fichier importé fait apparaître la liste"
    assert entry[0]["track_count"] == 1
    assert entry[0]["editable"] is False, "rien ne s’y ajoute à la main"


def test_imports_detail_keeps_imported_tracks_only_newest_first(app, tmp_path):
    """Un titre téléchargé n’y entre pas, un titre retiré non plus, et le plus récent passe devant."""
    older = add_track(app, tmp_path / "old.m4a", "Ancien", "X", added_at="2026-12-01T10:00:00Z")
    newer = add_track(app, tmp_path / "new.m4a", "Récent", "Y", added_at="2026-12-09T10:00:00Z")
    gone = add_track(app, tmp_path / "gone.m4a", "Retiré", "Z", added_at="2026-12-10T10:00:00Z")
    add_track(app, tmp_path / "dl.m4a", "Téléchargé", "W", added_at="2026-12-10T09:00:00Z",
              source="search", managed=1)
    # `save_track` ne retient pas `removed_at` (il n’est pas dans TRACK_FIELDS) : l’état se pose
    # explicitement, et le test vérifie qu’il est bien posé avant de mesurer la conséquence.
    with app.db() as conn:
        conn.execute("UPDATE tracks SET removed_at = ? WHERE id = ?", ("2026-12-10T11:00:00Z", gone))
        assert conn.execute("SELECT removed_at FROM tracks WHERE id = ?", (gone,)).fetchone()[0]

    with app.db() as conn:
        data = playlists.detail(conn, _imports_id(conn), app.music_dir())
    assert [t["id"] for t in data["tracks"]] == [newer, older]
    assert data["playlist"]["track_count"] == 2
    # La mosaïque suit le même contenu : aucune pochette ici, donc rien à montrer.
    assert data["playlist"]["covers"] == []


def test_imports_list_refuses_hand_writes(app, tmp_path):
    """Ajouter, retirer, renommer, supprimer : chaque geste est refusé, la liste appartient à Melos."""
    track_id = add_track(app, tmp_path / "aube.m4a", "Aube", "Les Fixtures")
    with app.db() as conn:
        pid = _imports_id(conn)
        calls = {
            "add": lambda: playlists.add_tracks(conn, pid, [track_id]),
            "remove": lambda: playlists.remove_track(conn, pid, track_id),
            "rename": lambda: playlists.rename(conn, pid, "Autre nom"),
            "delete": lambda: playlists.delete(conn, pid),
        }
        for label, call in calls.items():
            with pytest.raises(HttpError) as err:
                call()
            assert err.value.code == "playlist_locked", label
        assert conn.execute("SELECT COUNT(*) FROM playlists WHERE kind = 'imports'").fetchone()[0] == 1


def test_imports_list_is_first_and_radar_last(app, tmp_path):
    """L’ordre des listes système : « Importés » d’abord, les playlists à soi, le Radar en dernier."""
    add_track(app, tmp_path / "aube.m4a", "Aube", "Les Fixtures")
    with app.db() as conn:
        playlists.create(conn, "À moi")
        kinds = [p["kind"] for p in playlists.list_playlists(conn)]
    assert kinds[0] == "imports"
    assert kinds.index("user") < kinds.index("radar")


def test_imports_list_over_http(app, client, tmp_path):
    """La route rend la liste, et `?radar=0` la garde : elle n’est pas le Radar."""
    add_track(app, tmp_path / "aube.m4a", "Aube", "Les Fixtures")
    status, body = client.get("/api/playlists?radar=0")
    assert status == 200
    assert [p["kind"] for p in body["items"]] == ["imports"]
    status, detail = client.get(f"/api/playlists/{body['items'][0]['id']}")
    assert status == 200
    assert [t["title"] for t in detail["tracks"]] == ["Aube"]
