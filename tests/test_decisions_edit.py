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
from melos import custom_mixes, db


def _copy(directory: Path, name: str, source: str = "tone-a.m4a") -> Path:
    target = directory / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / source, target)
    return target


def _artist_id(app, name: str) -> int:
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()[0])


def _follow(app, artist_id: int, name: str, deezer_id: int) -> int:
    with app.db() as conn:
        cur = conn.execute(
            "INSERT INTO follows (artist_id, name, deezer_id, created_at) VALUES (?, ?, ?, ?)",
            (artist_id, name, deezer_id, db.now_iso()))
        return int(cur.lastrowid)


def _radar_release(app, follow_id: int, album_id: int, title: str) -> None:
    with app.db() as conn:
        conn.execute(
            "INSERT INTO radar_releases (deezer_album_id, follow_id, artist, title, release_date, "
            "record_type, queued_at) VALUES (?, ?, 'Ancien Nom', ?, '2026-11-01', 'album', ?)",
            (album_id, follow_id, title, db.now_iso()))


# ---------------------------------------------------------------- V2. aperçu de fusion

def _two_artists_one_album_title(app, tmp_path) -> tuple[int, int]:
    add_track(app, _copy(tmp_path, "a.m4a"), "Aube", "Ancien Nom", "Commun")
    add_track(app, _copy(tmp_path, "b.m4a"), "Brume", "Nouveau Nom", "Commun")
    return _artist_id(app, "Ancien Nom"), _artist_id(app, "Nouveau Nom")


def test_the_merge_preview_says_the_follow_and_the_radar_releases_it_would_erase(app, client,
                                                                                  tmp_path):
    """L’aperçu se taisait : fusionner un artiste suivi effaçait son suivi et ses sorties du Radar."""
    old, new = _two_artists_one_album_title(app, tmp_path)
    old_follow = _follow(app, old, "Ancien Nom", 111)
    _follow(app, new, "Nouveau Nom", 444)
    _radar_release(app, old_follow, 9001, "Première sortie")
    _radar_release(app, old_follow, 9002, "Deuxième sortie")

    status, body = client.get(f"/api/artists/{old}/merge-preview?into={new}")

    assert status == 200
    assert body["followed"] == {"kept": True, "absorbed": True}
    assert body["radar_releases"] == 2
    # Les clés déjà lues par les autres écrans ne bougent pas.
    assert body["tracks"] == 1 and body["albums"] == 1 and body["conflicts"] == ["Commun"]


def test_the_merge_preview_says_nothing_is_followed_when_nobody_is(app, client, tmp_path):
    old, new = _two_artists_one_album_title(app, tmp_path)

    status, body = client.get(f"/api/artists/{old}/merge-preview?into={new}")

    assert status == 200
    assert body["followed"] == {"kept": False, "absorbed": False}
    assert body["radar_releases"] == 0


def test_the_merge_preview_promises_no_lost_release_when_the_kept_artist_is_not_followed(
        app, client, tmp_path):
    """Le suivi de l’absorbé passe à l’artiste gardé : ses sorties du Radar ne partent pas."""
    old, new = _two_artists_one_album_title(app, tmp_path)
    old_follow = _follow(app, old, "Ancien Nom", 111)
    _radar_release(app, old_follow, 9001, "Première sortie")

    status, body = client.get(f"/api/artists/{old}/merge-preview?into={new}")

    assert status == 200
    assert body["followed"] == {"kept": False, "absorbed": True}
    assert body["radar_releases"] == 0
