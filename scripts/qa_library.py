"""Bibliothèque de démonstration pour la QA et les captures : 32 titres FICTIFS, ou N avec `--tracks`.

    .venv/bin/python scripts/qa_library.py <dossier>                 # 8 artistes, 8 albums, 32 titres
    .venv/bin/python scripts/qa_library.py <dossier> --tracks 500    # mesure d’import (docs/perf.md §5)

Chaque titre est un motif sonore court (24 à 38 s) généré par ffmpeg, en AAC, avec ses tags et sa
pochette intégrée (tests/fixtures/qa-covers, des compositions géométriques générées). Rien ici n’est
une vraie musique ni une vraie pochette. Les durées courtes rendent l’enchaînement automatique
observable en moins d’une minute.

Au-delà de 32 titres, les albums et les artistes supplémentaires sont numérotés (« Artiste 09 »,
« Album 09 », « Piste 09 1 ») : quatre pistes par album, huit albums par artiste, la même fabrication
et la même pochette de dossier que la bibliothèque de captures, pour que l’import d’un gros dossier
mesure le même travail par fichier.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from melos.config import find_ffmpeg  # noqa: E402
from melos.tags import write_m4a_tags  # noqa: E402

COVERS = ROOT / "tests" / "fixtures" / "qa-covers"

LIBRARY = [
    ("Néons Sauvages", "Zone franche", 2024, "zone-franche", ["Signal faible", "Haute tension", "Néon bleu", "Dernier métro"]),
    ("Lune Basse", "Après minuit", 2023, "apres-minuit", ["Après minuit", "Cartographie", "Marée lente", "Sans retour"]),
    ("Hélène Marais", "Verre trempé", 2022, "verre-trempe", ["Verre trempé", "Sous la pluie fine", "Lisière", "Onze heures"]),
    ("Ocelot Club", "Courant alternatif", 2025, "courant-alternatif", ["Haute fréquence", "Ligne de flottaison", "Courant alternatif", "Pixel"]),
    ("Kōji Arata", "Pacifique", 2024, "pacifique", ["Pacifique", "Vent du large", "Kyōto 5 h", "Sable noir"]),
    ("Tamsin Vale", "Satellite", 2021, "satellite", ["Satellite", "Orbite basse", "Retour sur Terre", "Silence radio"]),
    ("Les Pierres Bleues", "Rue des Martyrs", 2020, "rue-des-martyrs", ["Rue des Martyrs", "Pigalle 2 h", "Café fermé", "La dernière"]),
    ("Brume Électrique", "Atlas", 2025, "atlas", ["Atlas", "Méridien", "Boréal", "Équateur"]),
]

NOTES = [220.0, 246.94, 261.63, 293.66, 329.63, 349.23, 392.0, 440.0]


def make_track(ffmpeg: str, target: Path, seconds: int, base: float, step: float) -> None:
    # Two soft voices, a slow wobble: audible, not a fixed drone.
    expr = (f"0.10*sin(2*PI*{base}*t)*(0.6+0.4*sin(2*PI*t/{step}))"
            f"+0.06*sin(2*PI*{base * 1.5:.2f}*t+sin(2*PI*t/7))")
    cmd = [ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
           "-i", f"aevalsrc={expr}:s=44100:d={seconds}",
           "-af", f"afade=t=in:d=1,afade=t=out:st={seconds - 2}:d=2",
           "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(target)]
    subprocess.run(cmd, check=True)


def _extra_albums(wanted: int) -> list[tuple]:
    """Albums fictifs numérotés au delà des huit de LIBRARY, quatre pistes chacun.

    Huit albums par artiste, comme la bibliothèque de captures : un gros import tombe donc sur des
    albums de quatre pistes et des artistes qui en portent plusieurs, la forme que l’import relie au
    catalogue. `wanted` compte les titres à ajouter, pas les albums.
    """
    albums: list[tuple] = []
    index = len(LIBRARY)  # le premier album supplémentaire est le neuvième
    covers = [entry[3] for entry in LIBRARY]
    made = 0
    while made < wanted:
        artist = f"Artiste {index // 8 + 1:02d}"
        album = f"Album {index + 1:02d}"
        titles = [f"Piste {index + 1:02d} {k}" for k in range(1, 5)]
        albums.append((artist, album, 2019 + (index % 7), covers[index % len(covers)], titles))
        made += len(titles)
        index += 1
    return albums


def entries(tracks: int) -> list[tuple]:
    """Les albums à écrire pour obtenir `tracks` titres, dans l’ordre de LIBRARY puis des ajoutés."""
    albums: list[tuple] = []
    remaining = max(0, int(tracks))
    for artist, album, year, cover, titles in LIBRARY:
        if remaining <= 0:
            break
        kept = titles[:remaining]
        albums.append((artist, album, year, cover, kept))
        remaining -= len(kept)
    if remaining > 0:
        for artist, album, year, cover, titles in _extra_albums(remaining):
            if remaining <= 0:
                break
            kept = titles[:remaining]
            albums.append((artist, album, year, cover, kept))
            remaining -= len(kept)
    return albums


def build(out: Path, tracks: int = 32) -> int:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise SystemExit("ffmpeg est nécessaire pour générer la bibliothèque de démonstration.")
    count = 0
    for a, (artist, album, year, cover, titles) in enumerate(entries(tracks)):
        folder = out / artist / album
        folder.mkdir(parents=True, exist_ok=True)
        art = (COVERS / f"{cover}.jpg").read_bytes()
        for i, title in enumerate(titles, start=1):
            target = folder / f"{i:02d} {title}.m4a"
            seconds = 24 + ((a * 7 + i * 5) % 15)
            make_track(ffmpeg, target, seconds, NOTES[(a + i) % len(NOTES)], 3 + i)
            write_m4a_tags(target, title=title, artist=artist, album=album, album_artist=artist,
                           track_no=i, year=year, cover=art)
            count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Bibliothèque de démonstration fictive pour la QA.")
    parser.add_argument("folder", help="dossier à écrire")
    parser.add_argument("--tracks", type=int, default=32,
                        help="nombre de titres à générer (32 par défaut, la bibliothèque des captures)")
    args = parser.parse_args()
    if args.tracks < 1:
        parser.error("--tracks demande au moins un titre")
    dest = Path(args.folder).expanduser()
    if dest.exists() and any(dest.iterdir()):
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    print(f"{build(dest, args.tracks)} titres écrits dans {dest}")
