"""Bibliothèque synthétique pour mesurer les routes de lecture : N titres en quelques secondes.

    .venv/bin/python scripts/qa_bench_library.py <data_dir> --tracks 5000 [--seed 7]

Crée `<data_dir>/melos.db` par `melos.db.init`, puis insère en une seule transaction des
artistes, des albums, des titres (la plupart aimés), des écoutes réparties sur un an et
quelques playlists. Les chemins pointent sous `<data_dir>/../music` sans qu’aucun fichier
ne soit écrit : on mesure les listes et la recherche, jamais la lecture audio.

Déterministe à graine égale : deux exécutions avec le même --seed donnent la même base.
Les déclencheurs FTS remplissent l’index au fil des insertions, comme dans le code ; le
script vérifie à la fin qu’une recherche locale retrouve un titre généré et affiche le
résultat en JSON, avec le temps passé.
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from melos import db, library, models  # noqa: E402

# Un an d’écoutes et d’ajouts, à partir d’une date fixe : la graine seule décide du reste.
BASE = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
DAY = 86400

ARTIST_WORDS = ("Aube", "Brume", "Cendre", "Delta", "Écho", "Falaise", "Givre", "Halo", "Iris",
                "Jade", "Krypton", "Lueur", "Marée", "Nimbus", "Onde", "Phare", "Quartz",
                "Rive", "Sable", "Tundra", "Ulve", "Verve", "Watt", "Xénon", "Yard", "Zéphyr")
ARTIST_SHAPES = ("", " Club", " Trio", " Orchestra", " Sauvage", " Basse")
ALBUM_WORDS = ("Zone franche", "Après minuit", "Verre trempé", "Courant alternatif", "Pacifique",
               "Satellite", "Rue des Martyrs", "Atlas", "Méridien", "Boréal", "Équateur",
               "Sable noir", "Orbite basse", "Haute tension", "Silence radio", "Marée lente",
               "Ligne de flottaison", "Signal faible", "Nuit blanche", "Parallaxe")
TRACK_WORDS = ("Signal", "Marée", "Orbite", "Lisière", "Pixel", "Aurore", "Cobalt", "Dérive",
               "Éclipse", "Fugue", "Galet", "Horizon", "Isthme", "Jetée", "Klaxon", "Latitude",
               "Mirage", "Nocturne", "Orage", "Prisme", "Quai", "Reflux", "Sillage", "Tramontane")
TRACK_SHAPES = ("", " lointain", " bleu", " de minuit", " en boucle", " inversé", " lent")


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def build(data_dir: Path, tracks: int, seed: int) -> dict:
    rng = random.Random(seed)
    data_dir = Path(data_dir).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    music_dir = data_dir.parent / "music"
    path = data_dir / "melos.db"
    started = time.perf_counter()

    db.init(path)

    n_artists = max(1, tracks // 40)
    n_albums = max(1, tracks // 12)
    artist_rows = []
    for index in range(n_artists):
        word = ARTIST_WORDS[index % len(ARTIST_WORDS)]
        shape = ARTIST_SHAPES[(index // len(ARTIST_WORDS)) % len(ARTIST_SHAPES)]
        name = f"{word}{shape} {index + 1:03d}" if index >= len(ARTIST_WORDS) else f"{word}{shape}"
        artist_rows.append((index + 1, name, models.name_key(name), None, None, iso(BASE)))

    album_rows = []
    for index in range(n_albums):
        artist_id = index % n_artists + 1
        title = ALBUM_WORDS[index % len(ALBUM_WORDS)]
        if index >= len(ALBUM_WORDS):
            title = f"{title} {index // len(ALBUM_WORDS) + 1}"
        album_rows.append((index + 1, title, models.name_key(title), artist_id,
                           1990 + index % 36, None, None, iso(BASE), 1, iso(BASE)))

    track_rows = []
    for index in range(tracks):
        track_id = index + 1
        album_id = index % n_albums + 1
        artist_id = album_rows[album_id - 1][3]
        word = TRACK_WORDS[index % len(TRACK_WORDS)]
        shape = TRACK_SHAPES[(index // len(TRACK_WORDS)) % len(TRACK_SHAPES)]
        title = f"{word}{shape}"
        # Un titre sur huit sort de la bibliothèque (« aimé puis retiré »), le reste est aimé.
        removed = index % 8 == 7
        added = BASE + timedelta(seconds=rng.randrange(365 * DAY))
        liked_at = None if removed else iso(added + timedelta(seconds=rng.randrange(3600)))
        track_rows.append((
            track_id, title, artist_id, None, album_id, index % 12 + 1, 1,
            album_rows[album_id - 1][4], round(rng.uniform(95.0, 320.0), 1),
            str(music_dir / f"artiste-{artist_id:03d}" / f"album-{album_id:04d}" / f"{track_id:06d}.m4a"),
            rng.randrange(3_000_000, 9_000_000), "audio/mp4", None, "download" if removed else "import",
            1, 0 if removed else 1, liked_at, index % 7, None, iso(added),
        ))

    play_rows = []
    plays = max(1, tracks // 4)
    for index in range(plays):
        track_id = rng.randrange(1, tracks + 1)
        played = BASE + timedelta(seconds=rng.randrange(365 * DAY))
        play_rows.append((index + 1, track_id, iso(played), round(rng.uniform(20.0, 320.0), 1),
                          1 if rng.random() < 0.6 else 0))

    playlist_rows = []
    playlist_track_rows = []
    with db.connect(path) as conn:
        # db.init a déjà créé la playlist Radar : on numérote les nôtres à la suite.
        first_id = (conn.execute("SELECT COALESCE(MAX(id), 0) FROM playlists").fetchone()[0] or 0) + 1
    for index in range(4):
        playlist_id = first_id + index
        created = iso(BASE + timedelta(seconds=rng.randrange(365 * DAY)))
        playlist_rows.append((playlist_id, f"Banc {index + 1}", "user", None, created, created))
        chosen = rng.sample(range(1, tracks + 1), min(40, tracks))
        for position, track_id in enumerate(chosen, 1):
            playlist_track_rows.append((playlist_id, track_id, position, created))

    with db.connect(path) as conn:
        conn.executemany(
            "INSERT INTO artists (id, name, name_key, deezer_id, image_url, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", artist_rows)
        conn.executemany(
            "INSERT INTO albums (id, title, title_key, artist_id, year, cover, deezer_id, created_at, "
            "liked, liked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", album_rows)
        conn.executemany(
            "INSERT INTO tracks (id, title, artist_id, artist_credit, album_id, track_no, disc_no, year, "
            "duration, path, size, mime, cover, source, managed, liked, liked_at, play_count, "
            "last_played_at, added_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", track_rows)
        conn.executemany("INSERT INTO plays (id, track_id, played_at, seconds, completed) "
                         "VALUES (?, ?, ?, ?, ?)", play_rows)
        conn.executemany("INSERT INTO playlists (id, name, kind, description, created_at, updated_at) "
                         "VALUES (?, ?, ?, ?, ?, ?)", playlist_rows)
        conn.executemany("INSERT INTO playlist_tracks (playlist_id, track_id, position, added_at) "
                         "VALUES (?, ?, ?, ?)", playlist_track_rows)

    elapsed = time.perf_counter() - started

    sample = track_rows[len(track_rows) // 2][1]
    expression = library._fts_expression(sample)
    with db.connect(path) as conn:
        found = conn.execute(
            "SELECT COUNT(*) FROM tracks_fts JOIN tracks t ON t.id = tracks_fts.rowid "
            "WHERE tracks_fts MATCH ? AND t.liked = 1", (expression,)).fetchone()[0]
        counts = {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for table in ("artists", "albums", "tracks", "plays", "playlists",
                                "playlist_tracks", "tracks_fts")}
        liked = conn.execute("SELECT COUNT(*) FROM tracks WHERE liked = 1").fetchone()[0]

    return {
        "data_dir": str(data_dir),
        "db": str(path),
        "seed": seed,
        "requested_tracks": tracks,
        "counts": counts,
        "liked": liked,
        "elapsed_s": round(elapsed, 3),
        "search_sample": sample,
        "search_hits": found,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bibliothèque synthétique pour le banc Melos.")
    parser.add_argument("data_dir", type=Path, help="dossier de données (contient melos.db)")
    parser.add_argument("--tracks", type=int, default=5000, help="nombre de titres (défaut 5000)")
    parser.add_argument("--seed", type=int, default=7, help="graine (défaut 7)")
    args = parser.parse_args(argv)
    if args.tracks < 1:
        parser.error("--tracks doit valoir au moins 1")
    summary = build(args.data_dir, args.tracks, args.seed)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
