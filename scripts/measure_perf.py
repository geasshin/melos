#!/usr/bin/env python3
"""Mesure la partie locale d’un téléchargement Melos et la taille d’une bibliothèque (P2, P8).

    /Users/aurelientrouble/Documents/Hermes/melos/.venv/bin/python scripts/measure_perf.py

Aucun accès réseau : yt-dlp n’est jamais appelé. Le fichier que YouTube aurait fourni est
remplacé par un m4a de référence fabriqué localement (310 s, AAC 128 kbit/s, fragmenté comme
un « DASH m4a »), puis les étapes que `melos/downloader.py` exécute après le réseau sont
chronométrées sur 10 et 100 morceaux : conversion du conteneur, ouvertures mutagen, pochette,
écriture des tags, relecture de la durée, déplacement, insertion en base.

Les tailles viennent de `scripts/qa_library.py` (100 fichiers synthétiques), du dossier de
musique et du dossier de pochettes réels s’ils existent (seuls des `stat` sont faits : aucun
nom de titre n’est lu), et d’archives de sauvegarde fabriquées par `melos.backup.export` sur
des bases de 1 000 et 5 000 titres (`scripts/qa_bench_library.py`).

Options :

    --work DIR              dossier de travail (défaut : temporaire, supprimé à la fin)
    --reuse                 réutilise une bibliothèque de référence déjà écrite dans --work
    --tracks N              titres de la bibliothèque de référence (défaut 100)
    --iterations 10 100     échelles mesurées (défaut 10 et 100)
    --avconvert N           morceaux du repli avconvert (défaut 10 ; coût fixe de 2,2 s)
    --sizes 1000 5000       tailles des bases et archives mesurées (défaut 1000 et 5000)
    --library DIR           dossier de musique réel (défaut ~/Music/Melos si présent)
    --covers DIR            dossier de pochettes réel (défaut celui de Melos si présent)
    --data-dir DIR          dossier de données réel (défaut Application Support/Melos)
    --keep                  garde le dossier de travail
    --json                  n’imprime que le résultat machine (JSON)

Le script est rejouable : deux exécutions d’affilée donnent les mêmes ordres de grandeur.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sqlite3
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import qa_bench_library  # noqa: E402
import qa_library  # noqa: E402

from melos import audio, backup, covers, dlqueue, downloader, models, tags  # noqa: E402
from melos.config import Config, find_ffmpeg  # noqa: E402
from melos.server import MelosApp  # noqa: E402

REF_SECONDS = 310
REF_BITRATE = "128k"
QA_COVERS = ROOT / "tests" / "fixtures" / "qa-covers"
DEFAULT_KEEP_BACKUPS = backup.DEFAULT_KEEP
DISK_BYTES = 512 * 1_000_000_000  # un disque de 512 Go, l’unité annoncée par le vendeur
COVER_CAP_FOR_TIMING = 179_000  # au delà, save_cover passe par sips : on mesure le cas courant
COVERS_PER_TRACK_FALLBACK = 0.25  # 15 pochettes pour 60 titres, mesuré sur la bibliothèque réelle


# ---------------------------------------------------------------- affichage

def fr(value: float, digits: int = 1) -> str:
    """Nombre à la française : virgule décimale, espace fine comme séparateur de milliers."""
    return f"{value:,.{digits}f}".replace(",", "\u202f").replace(".", ",")


def mb(value: float, digits: int = 1) -> str:
    return f"{fr(value / 1_000_000, digits)} Mo"


def size(value: float, digits: int = 1) -> str:
    """Une taille lisible : Go, Mo ou Ko selon l’ordre de grandeur."""
    if value >= 1_000_000_000:
        return f"{fr(value / 1_000_000_000, digits)} Go"
    if value >= 1_000_000:
        return f"{fr(value / 1_000_000, digits)} Mo"
    return f"{fr(value / 1_000, digits)} Ko"


def table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [len(h) for h in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = ["  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)),
             "  ".join("─" * width for width in widths)]
    for row in rows:
        lines.append("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)))
    return "\n".join(lines)


def section(title: str) -> None:
    print()
    print(title)
    print("─" * len(title))


def machine_info() -> dict[str, Any]:
    def sysctl(name: str) -> str:
        try:
            return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True,
                                  check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    info = {
        "cpu": sysctl("machdep.cpu.brand_string") or platform.processor() or "inconnu",
        "os": f"macOS {platform.mac_ver()[0]}" if sys.platform == "darwin" else platform.platform(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "cores": os.cpu_count() or 0,
        "memory_gb": round(int(sysctl("hw.memsize") or 0) / 1e9, 1),
    }
    return info


# ---------------------------------------------------------------- fichiers

def audio_files(root: Path | None) -> list[Path]:
    if not root or not root.is_dir():
        return []
    exts = {ext.lower() for ext in audio.PLAYABLE_EXTS}
    return sorted(path for path in root.rglob("*")
                  if path.is_file() and path.suffix.lower() in exts)


def size_stats(paths: list[Path]) -> dict[str, Any] | None:
    if not paths:
        return None
    sizes = [path.stat().st_size for path in paths]
    return {
        "count": len(sizes),
        "bytes": sum(sizes),
        "mean": statistics.fmean(sizes),
        "median": statistics.median(sizes),
        "min": min(sizes),
        "max": max(sizes),
    }


def tree_sizes(root: Path) -> dict[str, int]:
    """Taille de chaque entrée de premier niveau d’un dossier, par `stat`, noms seuls."""
    out: dict[str, int] = {}
    if not root.is_dir():
        return out
    for entry in sorted(root.iterdir()):
        try:
            if entry.is_file():
                out[entry.name] = entry.stat().st_size
            elif entry.is_dir():
                total = 0
                for path in entry.rglob("*"):
                    try:
                        if path.is_file():
                            total += path.stat().st_size
                    except OSError:
                        continue
                out[entry.name] = total
        except OSError:
            continue
    return out


def make_reference(work: Path) -> tuple[Path, Path | None]:
    """Un m4a de référence proche d’un titre réel, et sa copie fragmentée (« DASH m4a »)."""
    ffmpeg = find_ffmpeg()
    standard = work / "reference.m4a"
    fragmented = work / "reference-fragmente.m4a"
    if not ffmpeg:
        # Sans ffmpeg, aucun fichier fragmenté ne peut être fabriqué : la chaîne sera mesurée
        # sur un conteneur déjà standard, et la conversion sera déclarée non mesurée.
        fallback = next(iter(sorted((work / "lib").rglob("*.m4a"))), None) if (work / "lib").is_dir() else None
        if not fallback:
            raise SystemExit("ffmpeg est nécessaire pour fabriquer le fichier de référence.")
        return fallback, None
    expression = ("0.10*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*t/7))"
                  " + 0.06*sin(2*PI*330*t+sin(2*PI*t/11))")
    subprocess.run([
        ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
        "-i", f"aevalsrc={expression}:s=44100:d={REF_SECONDS}",
        "-af", f"afade=t=in:d=1,afade=t=out:st={REF_SECONDS - 2}:d=2",
        "-c:a", "aac", "-b:a", REF_BITRATE, "-movflags", "+faststart", str(standard),
    ], check=True)
    subprocess.run([
        ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-i", str(standard),
        "-c", "copy", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", str(fragmented),
    ], check=True)
    if not audio.is_fragmented_mp4(fragmented):
        raise SystemExit("la copie fragmentée n’est pas un MP4 fragmenté : mesure impossible.")
    return standard, fragmented


_COVER_CACHE: dict[int, bytes] = {}


def make_cover_bytes(target_bytes: int) -> bytes:
    """Une pochette JPEG dont la taille s’approche de la moyenne mesurée.

    Les pochettes de QA sont des aplats qui pèsent trois fois moins qu’une vraie pochettes :
    on demande à `sips` plusieurs rendus et on garde le plus proche de la cible. Pas de
    remplissage par des zéros : un zip compresserait ce remplissage et l’archive mesurée
    serait fausse.
    """
    if target_bytes in _COVER_CACHE:
        return _COVER_CACHE[target_bytes]
    fixture = QA_COVERS / "pacifique.jpg"
    base = fixture.read_bytes()
    sips = shutil.which("sips") or "/usr/bin/sips"
    if os.path.exists(sips):
        variants = ((640, 92), (640, 100), (800, 96), (900, 92), (1000, 90),
                    (1200, 90), (1400, 88))
        best: tuple[int, bytes] | None = None
        tmp = Path(tempfile.mkdtemp(prefix="melos-cover-"))
        try:
            for px, quality in variants:
                out = tmp / f"{px}-{quality}.jpg"
                subprocess.run([sips, "-Z", str(px), "-s", "format", "jpeg",
                                "-s", "formatOptions", str(quality), str(fixture),
                                "--out", str(out)], capture_output=True, timeout=30)
                if not out.exists() or out.stat().st_size == 0:
                    continue
                found = out.stat().st_size
                if best is None or abs(found - target_bytes) < abs(best[0] - target_bytes):
                    best = (found, out.read_bytes())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if best:
            base = best[1]
    _COVER_CACHE[target_bytes] = base
    return base


def unique_cover(base: bytes, index: int) -> bytes:
    """Les mêmes octets plus un marqueur : `save_cover` écrit vraiment un fichier par titre."""
    return base + struct.pack("<I", index & 0xFFFFFFFF)


# ---------------------------------------------------------------- une chaîne, comme le code

def _tool(app: MelosApp, name: str) -> str | None:
    """Le chemin d’un outil externe, ou None : `app.tools` mêle chemins et couple JS."""
    value = app.tools.get(name)
    return value if isinstance(value, str) else None


def run_one(app: MelosApp, *, source: Path, tmp_path: Path, cover: bytes, title: str,
            artist: str, album: str, track_no: int, index: int) -> dict[str, float]:
    """Exécute la chaîne locale de `_fetch_and_store` sur une copie, étape par étape.

    Le réseau est absent : la source est déjà sur disque. `source` est copié en `tmp_path`
    avant l’appel, hors chronomètre, comme le fichier que yt-dlp aurait écrit.
    """
    shutil.copyfile(source, tmp_path)
    marks: dict[str, float] = {}
    last = time.perf_counter_ns()

    def tick(name: str) -> None:
        nonlocal last
        now = time.perf_counter_ns()
        marks[name] = (now - last) / 1_000_000
        last = now

    audio.ensure_standard_m4a(tmp_path, ffmpeg=_tool(app, "ffmpeg"),
                              avconvert=_tool(app, "avconvert"))
    tick("remux")

    downloader._ensure_readable_audio(tmp_path)
    downloader._mp4_codec(tmp_path)
    tick("mutagen")

    cover_name = covers.save_cover(app.config.covers_dir, cover)
    square = covers.is_square_image(cover)
    tick("cover")
    # Deuxième passage : la pochette est déjà là (cas courant d’un album entier). Hors chaîne.
    covers.save_cover(app.config.covers_dir, cover)
    tick("cover_cached")

    tags.write_m4a_tags(tmp_path, title=title, artist=artist, album=album,
                        album_artist=artist, track_no=track_no, year=2024, cover=cover)
    tick("tags")

    duration = downloader._read_duration(tmp_path, REF_SECONDS)
    tick("duration")

    target = downloader.final_path(app.music_dir(), artist, album, title, track_no)
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(tmp_path, target)
    size = target.stat().st_size
    tick("move")

    with app.db() as conn:
        artist_id = models.upsert_artist(conn, artist)
        album_id = models.upsert_album(conn, album, artist_id, 2024, cover_name if square else None)
        track_id, _created = models.save_track(conn, {
            "title": title,
            "artist_id": artist_id,
            "artist_credit": artist,
            "album_id": album_id,
            "track_no": track_no,
            "disc_no": 1,
            "year": 2024,
            "duration": duration,
            "path": str(target),
            "size": size,
            "mime": "audio/mp4",
            "cover": cover_name,
            "source": "search",
            "managed": 1,
            "yt_id": f"perf-{index:06d}",
            "isrc": None,
            "mtime": target.stat().st_mtime,
        })
        dlqueue.apply_liked(conn, track_id, True)
    tick("db")

    marks["total"] = sum(value for key, value in marks.items() if key != "cover_cached")
    return marks


STEP_LABELS = {
    "remux": "Conversion du conteneur (ffmpeg)",
    "mutagen": "Ouvertures mutagen (durée + codec)",
    "cover": "Pochette : écriture + contrôle carré",
    "tags": "Écriture des tags + pochette intégrée",
    "duration": "Relecture de la durée",
    "move": "Nom final + déplacement",
    "db": "Insertion en base (artiste, album, titre, like)",
    "total": "Chaîne complète, hors réseau",
}
STEP_ORDER = ["remux", "mutagen", "cover", "tags", "duration", "move", "db", "total"]


def measure_chain(work: Path, source: Path, standard: Path, cover_base: bytes,
                  tracks: int) -> dict[str, Any]:
    """N morceaux, chacun dans une copie neuve, base et dossier musique neufs."""
    folder = work / f"chaine-{tracks}"
    shutil.rmtree(folder, ignore_errors=True)
    data_dir = folder / "data"
    music_dir = folder / "music"
    (data_dir / "covers").mkdir(parents=True, exist_ok=True)
    music_dir.mkdir(parents=True, exist_ok=True)
    (music_dir / downloader.TEMP_DIR_NAME).mkdir(parents=True, exist_ok=True)
    app = MelosApp(Config(data_dir=data_dir, music_dir=music_dir, background=False, network=False))

    results: dict[str, list[float]] = {key: [] for key in STEP_ORDER}
    results["cover_cached"] = []
    for index in range(tracks):
        marks = run_one(
            app,
            source=source,
            tmp_path=music_dir / ".melos-tmp" / f"{index:04d}.m4a",
            cover=unique_cover(cover_base, index),
            title=f"Titre de mesure {index:04d}",
            artist=f"Artiste {index // 96:02d}",
            album=f"Album {index // 12:02d}",
            track_no=index % 12 + 1,
            index=index,
        )
        for key in STEP_ORDER:
            results[key].append(marks[key])
        results["cover_cached"].append(marks["cover_cached"])

    # Le contrôle d’un fichier déjà standard : un scan de boîtes, sans écriture.
    noop: list[float] = []
    for _ in range(tracks):
        started = time.perf_counter_ns()
        audio.ensure_standard_m4a(standard, ffmpeg=_tool(app, "ffmpeg"),
                                  avconvert=_tool(app, "avconvert"))
        noop.append((time.perf_counter_ns() - started) / 1_000_000)
    results["noop"] = noop

    summary = {}
    for key, values in results.items():
        if values:
            summary[key] = {
                "median_ms": round(statistics.median(values), 2),
                "max_ms": round(max(values), 2),
                "min_ms": round(min(values), 2),
                "count": len(values),
            }
    return {
        "tracks": tracks,
        "data_dir": str(data_dir),
        "music_dir": str(music_dir),
        "steps": summary,
        "db_bytes": (data_dir / "melos.db").stat().st_size,
    }


def measure_remux_tool(work: Path, fragmented: Path, count: int, tool: str,
                       ffmpeg: str | None, avconvert: str | None) -> dict[str, Any]:
    """Conversion seule, N copies, pour comparer avconvert et ffmpeg."""
    folder = work / f"remux-{tool}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    values: list[float] = []
    for index in range(count):
        path = folder / f"{index:04d}.m4a"
        shutil.copyfile(fragmented, path)
        started = time.perf_counter_ns()
        used = audio.ensure_standard_m4a(path, ffmpeg=ffmpeg if tool == "ffmpeg" else None,
                                         avconvert=avconvert if tool == "avconvert" else None)
        values.append((time.perf_counter_ns() - started) / 1_000_000)
        if used != tool:
            raise SystemExit(f"conversion {tool} non effectuée : {used!r}")
    return {"tool": tool, "count": count, "median_ms": round(statistics.median(values), 2),
            "max_ms": round(max(values), 2)}


# ---------------------------------------------------------------- tailles

def measure_archives(work: Path, sizes: list[int], cover_bytes: int,
                     covers_per_track: float) -> dict[int, dict[str, Any]]:
    """Fabrique une base de N titres, ses pochettes, puis une archive comme la vraie."""
    out: dict[int, dict[str, Any]] = {}
    cover = make_cover_bytes(cover_bytes)
    for tracks in sizes:
        folder = work / f"banc-{tracks}"
        shutil.rmtree(folder, ignore_errors=True)
        data_dir = folder / "data"
        music_dir = folder / "music"
        summary = qa_bench_library.build(data_dir, tracks=tracks, seed=7)
        db_size = (data_dir / "melos.db").stat().st_size
        count = max(1, round(tracks * covers_per_track))
        covers_dir = data_dir / "covers"
        covers_dir.mkdir(parents=True, exist_ok=True)
        for index in range(count):
            (covers_dir / f"{index:020x}.jpg").write_bytes(cover)
        app = MelosApp(Config(data_dir=data_dir, music_dir=music_dir, background=False,
                              network=False))
        started = time.perf_counter_ns()
        archive = backup.export(app)
        elapsed = (time.perf_counter_ns() - started) / 1_000_000
        out[tracks] = {
            "tracks": tracks,
            "albums": summary["counts"]["albums"],
            "covers": count,
            "db_bytes": db_size,
            "archive_bytes": archive.stat().st_size,
            "export_ms": round(elapsed, 1),
        }
        archive.unlink(missing_ok=True)  # l’archive de mesure ne reste pas dans le dossier
    return out


def projections(archive: dict[int, dict[str, Any]], avg_track: float, avg_cover: float,
                covers_per_track: float) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for tracks, measured in archive.items():
        music = tracks * avg_track
        covers_total = tracks * covers_per_track * avg_cover
        archives = DEFAULT_KEEP_BACKUPS * measured["archive_bytes"]
        total = music + covers_total + measured["db_bytes"] + archives
        out[tracks] = {
            "tracks": tracks,
            "music_bytes": round(music),
            "covers_bytes": round(covers_total),
            "db_bytes": measured["db_bytes"],
            "archive_bytes": measured["archive_bytes"],
            "archives_bytes": round(archives),
            "total_bytes": round(total),
            "total_per_track": round(total / tracks),
            "percent_of_512gb": round(total / DISK_BYTES * 100, 2),
        }
    return out


# ---------------------------------------------------------------- principal

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mesure locale du débit et de l’espace de Melos.")
    parser.add_argument("--work", type=Path, help="dossier de travail (défaut : temporaire)")
    parser.add_argument("--reuse", action="store_true",
                        help="réutilise la bibliothèque de référence déjà présente")
    parser.add_argument("--tracks", type=int, default=100, help="titres de la bibliothèque de mesure")
    parser.add_argument("--iterations", type=int, nargs="+", default=[10, 100])
    parser.add_argument("--avconvert", type=int, default=10, help="essais du repli avconvert")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 5000])
    parser.add_argument("--library", type=Path, default=Path.home() / "Music" / "Melos")
    parser.add_argument("--covers", type=Path,
                        default=Path.home() / "Library" / "Application Support" / "Melos" / "covers")
    parser.add_argument("--data-dir", type=Path,
                        default=Path.home() / "Library" / "Application Support" / "Melos")
    parser.add_argument("--keep", action="store_true", help="garde le dossier de travail")
    parser.add_argument("--json", action="store_true", help="sortie machine seule")
    args = parser.parse_args(argv)

    work = (args.work or Path(tempfile.mkdtemp(prefix="melos-perf-"))).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    info = machine_info()
    result: dict[str, Any] = {
        "machine": info, "reference": {}, "chain": [], "sizes": {},
        "archives": {}, "projections": {},
        "not_measured": [
            "le réseau : yt-dlp et la résolution YouTube Music",
            "le téléchargement de la pochette distante",
            "la conversion réelle d’un fichier non AAC (transcode_to_aac)",
            "le rendu de l’écran et la première peinture",
        ],
    }

    def progress(message: str) -> None:
        if not args.json:
            print(message)

    try:
        # --- la bibliothèque de référence et le fichier à convertir
        lib = work / "lib"
        existing = list(lib.rglob("*.m4a")) if lib.is_dir() else []
        if args.reuse and len(existing) >= args.tracks:
            pass
        else:
            if not args.json:
                section("Fabrication de la bibliothèque de référence")
            qa_library.build(lib, tracks=args.tracks)
            progress(f"{args.tracks} titres synthétiques écrits dans {lib}")
        lib_stats = size_stats(audio_files(lib)) or {}
        standard, fragmented = make_reference(work)
        ref_size = standard.stat().st_size
        if fragmented is None:
            STEP_LABELS["remux"] = "Conversion du conteneur (non mesurée, ffmpeg absent)"
        result["reference"] = {
            "path": str(standard),
            "fragmented": str(fragmented) if fragmented else None,
            "seconds": REF_SECONDS,
            "bitrate": REF_BITRATE,
            "bytes": ref_size,
        }

        # --- tailles réelles (stat seulement, aucun nom de titre n’est lu)
        real_tracks = size_stats(audio_files(args.library))
        real_covers = size_stats(sorted(
            p for p in args.covers.rglob("*")
            if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        )) if args.covers.is_dir() else None
        data_tree = tree_sizes(args.data_dir)
        db_path = args.data_dir / "melos.db"
        real_db = db_path.stat().st_size if db_path.is_file() else 0
        result["sizes"] = {
            "qa_library": lib_stats,
            "real_library": real_tracks,
            "real_covers": real_covers,
            "real_db_bytes": real_db,
            "data_dir": data_tree,
        }

        avg_cover = (real_covers["mean"] if real_covers else
                     statistics.fmean(p.stat().st_size for p in QA_COVERS.glob("*.jpg")))
        covers_per_track = (real_covers["count"] / real_tracks["count"]
                            if real_covers and real_tracks else COVERS_PER_TRACK_FALLBACK)
        cover_base = make_cover_bytes(min(int(avg_cover), COVER_CAP_FOR_TIMING))
        chain_source = fragmented or standard  # sans ffmpeg, aucune copie fragmentée n’existe

        # --- la chaîne locale, à chaque échelle
        for tracks in args.iterations:
            progress(f"Chaîne locale : {tracks} morceaux…")
            summary = measure_chain(work, chain_source, standard, cover_base, tracks)
            result["chain"].append(summary)

        # --- avconvert contre ffmpeg, conversion seule
        avconvert_result = None
        if args.avconvert and fragmented is not None and os.path.exists("/usr/bin/avconvert"):
            avconvert_result = measure_remux_tool(work, fragmented, args.avconvert, "avconvert",
                                                  None, "/usr/bin/avconvert")
            result["remux_avconvert"] = avconvert_result
        if fragmented is not None and find_ffmpeg():
            result["remux_ffmpeg"] = measure_remux_tool(work, fragmented, args.avconvert or 10,
                                                        "ffmpeg", find_ffmpeg(), None)

        # --- les archives, puis les projections
        progress(f"Archives de sauvegarde : {', '.join(str(n) for n in args.sizes)} titres…")
        archives = measure_archives(work, args.sizes, int(avg_cover), covers_per_track)
        result["archives"] = archives
        avg_track = real_tracks["mean"] if real_tracks else lib_stats.get("mean", 0)
        result["projections"] = projections(archives, avg_track, avg_cover, covers_per_track)

        if not args.json:
            print()
            print("Melos · mesure locale du débit et de l’espace (P2, P8)")
            print(f"Machine : {info['cpu']}, {info['os']}, Python {info['python']}, "
                  f"SQLite {info['sqlite']}, {info['cores']} cœurs, {info['memory_gb']} Go")
            print(f"Référence : {REF_SECONDS} s, AAC {REF_BITRATE}, {size(ref_size)}"
                  + (", fragmentée" if fragmented else ", standard (ffmpeg absent)"))

            section("1. Étapes locales d’un morceau (ms, médiane et pire cas)")
            headers = ["Étape"]
            for summary in result["chain"]:
                headers += [f"{summary['tracks']} médiane", f"{summary['tracks']} pire"]
            rows = []
            noop_values = [summary["steps"]["noop"] for summary in result["chain"]]
            row = ["Vérification du conteneur (déjà standard)"]
            for item in noop_values:
                row += [fr(item["median_ms"], 2), fr(item["max_ms"], 2)]
            rows.append(row)
            for key in STEP_ORDER:
                label = STEP_LABELS[key]
                row = [label]
                for summary in result["chain"]:
                    step = summary["steps"].get(key)
                    row += [fr(step["median_ms"], 2) if step else "absent",
                            fr(step["max_ms"], 2) if step else "absent"]
                rows.append(row)
            row = ["Pochette déjà en cache (déduplication)"]
            for summary in result["chain"]:
                step = summary["steps"].get("cover_cached")
                row += [fr(step["median_ms"], 2) if step else "absent",
                        fr(step["max_ms"], 2) if step else "absent"]
            rows.append(row)
            print(table(headers, rows))

            if avconvert_result:
                section("2. Conversion seule, fragmenté vers standard (ms)")
                rows = []
                for key in ("remux_ffmpeg", "remux_avconvert"):
                    tool = result.get(key)
                    if tool:
                        rows.append([tool["tool"], str(tool["count"]),
                                     fr(tool["median_ms"], 2), fr(tool["max_ms"], 2)])
                print(table(["Outil", "Essais", "Médiane", "Pire"], rows))

            section("3. Tailles mesurées")
            rows = []
            if lib_stats:
                rows.append(["Bibliothèque QA", f"{lib_stats['count']}",
                             size(lib_stats["bytes"]), size(lib_stats["mean"])])
            if real_tracks:
                rows.append(["Bibliothèque réelle", f"{real_tracks['count']}",
                             size(real_tracks["bytes"]), size(real_tracks["mean"])])
            if real_covers:
                rows.append(["Pochettes réelles", f"{real_covers['count']}",
                             size(real_covers["bytes"]), size(real_covers["mean"])])
            if real_db:
                rows.append(["Base réelle", "1", size(real_db), ""])
            for tracks, item in archives.items():
                rows.append([f"Archive {tracks} titres", f"{item['covers']} pochettes",
                             size(item["archive_bytes"]), f"base {size(item['db_bytes'])}"])
            print(table(["Objet", "Nombre", "Total", "Moyenne"], rows))

            section("4. Projection sur un disque de 512 Go")
            rows = []
            for tracks, item in result["projections"].items():
                rows.append([f"{tracks} titres", mb(item["music_bytes"]),
                             mb(item["covers_bytes"]), mb(item["db_bytes"]),
                             mb(item["archives_bytes"]), mb(item["total_bytes"]),
                             f"{fr(item['percent_of_512gb'], 2)} %"])
            print(table(["Échelle", "Musique", "Pochettes", "Base", f"{DEFAULT_KEEP_BACKUPS} archives",
                         "Total", "du disque"], rows))

            if data_tree:
                section("5. Dossier de données réel (hors musique)")
                rows = [[name, size(value)] for name, value in
                        sorted(data_tree.items(), key=lambda kv: kv[1], reverse=True)]
                print(table(["Entrée", "Taille"], rows))

            print()
            print("Non mesuré : le réseau (yt-dlp, résolution YouTube Music, téléchargement de la")
            print("pochette), la conversion réelle d’un fichier non AAC, et le rendu de l’écran.")
            print(f"Dossier de travail : {work}" + ("" if args.keep else " (supprimé à la fin)"))

        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        if not args.keep and args.work is None:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
