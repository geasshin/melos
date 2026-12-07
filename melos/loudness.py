"""Niveau sonore mesuré de chaque fichier, et le gain qui nivelle vers le bas.

Décision A10 du 7 décembre 2026 : les titres d’un même disque sortent à des niveaux très
différents, et sauter de l’un à l’autre oblige à toucher le volume. Melos mesure donc le
niveau intégré de chaque fichier avec ffmpeg (EBU R128, en LUFS), le garde en base, et le
client baisse le volume des plus forts au rendu (`audio.volume`) : on nivelle vers le bas,
jamais vers le haut, et le fichier n’est ni ré-encodé ni touché.

Le rendu passe par `audio.volume`, pas par le Web Audio : sur iPhone, le Web Audio ne joue
pas écran verrouillé (mesuré le 4 décembre 2026).

    measure(path, ffmpeg) -> float | None      niveau intégré en LUFS, None si incertain
    gain(loudness, target=TARGET_LUFS) -> float    0.25..1.0, jamais d’amplification
    measure_pending(app, limit=10) -> int      mesure un lot de titres jamais mesurés
"""
from __future__ import annotations

import logging
import math
import os
import re
import subprocess

from . import db
from .config import find_ffmpeg

log = logging.getLogger("melos.loudness")

# Cible du nivèlement, en LUFS : le repère de Sound Check d’Apple. Les titres plus forts sont
# baissés vers cette cible ; ceux qui sont en dessous gardent leur volume (aucune amplification).
TARGET_LUFS = -16.0
# Plancher du gain (environ -12 dB) : un titre écrasé par la compression ne doit pas devenir
# inaudible, et une mesure aberrante ne doit pas couper le son.
MIN_GAIN = 0.25
# ffmpeg mesure le silence à -70.0 LUFS : ce n’est pas un niveau, c’est l’absence de son.
SILENCE_LUFS = -70.0
# Un morceau de dix minutes se mesure en quelques secondes ; au-delà, le fichier est suspect.
MEASURE_TIMEOUT = 120.0
# Titres mesurés par réveil du planificateur : un lot court, ffmpeg travaille sans bloquer la boucle.
BATCH = 10

# La ligne du résumé d’ebur128 : «     I:         -21.8 LUFS ». Avec framelog=quiet, seul le
# résumé reste ; on prend la dernière occurrence, qui est toujours celle du résumé.
_INTEGRATED = re.compile(r"^\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS\s*$", re.MULTILINE)


def parse_lufs(output: str | bytes | None) -> float | None:
    """Niveau intégré lu dans la sortie d’erreur d’ebur128, ou None (silence, illisible, -inf)."""
    if not output:
        return None
    text = output.decode("utf-8", "replace") if isinstance(output, bytes) else str(output)
    matches = _INTEGRATED.findall(text)
    if not matches:
        return None
    try:
        value = float(matches[-1])
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value <= SILENCE_LUFS:
        return None
    return value


def measure(path: str | os.PathLike, ffmpeg: str | None = None) -> float | None:
    """Niveau intégré du fichier en LUFS, sans le modifier ; None si ffmpeg manque ou échoue.

    Une seule passe de décodage : l’audio part vers le filtre ebur128 puis vers la sortie nulle.
    `-nostdin` évite que ffmpeg attende une entrée quand Melos tourne sans terminal.
    """
    tool = ffmpeg or find_ffmpeg()
    if not tool:
        return None
    try:
        result = subprocess.run(
            [tool, "-nostdin", "-nostats", "-hide_banner", "-i", str(path),
             "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
            capture_output=True, text=True, timeout=MEASURE_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug("mesure impossible pour %s : %s", path, exc)
        return None
    # Un fichier dont une piste est abîmée peut sortir en erreur après avoir mesuré l’audio :
    # on lit la sortie telle quelle, et l’absence de résumé donne None.
    return parse_lufs(result.stderr)


def gain(loudness: float | None, target: float = TARGET_LUFS) -> float:
    """Gain à appliquer au rendu : 10 ** ((cible - niveau) / 20), borné à [MIN_GAIN, 1.0].

    Un titre non mesuré (None), un silence ou une valeur aberrante gardent 1.0 : on ne baisse
    que ce qu’on a réellement mesuré, et jamais au point de rendre un titre inaudible.
    """
    if loudness is None:
        return 1.0
    try:
        value = float(loudness)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(value) or value <= SILENCE_LUFS:
        return 1.0
    return max(MIN_GAIN, min(1.0, 10 ** ((target - value) / 20)))


def pending(app, limit: int = BATCH) -> list[tuple[int, str]]:
    """Titres jamais mesurés dont le fichier est là. Une connexion courte, aucune mesure ici.

    Un fichier absent n’est pas marqué : il peut revenir (disque externe rebranché) et sera
    mesuré à ce moment-là. On lit quelques candidats de plus que le lot pour qu’une série de
    fichiers absents ne bloque pas la file.
    """
    with app.db() as conn:
        rows = conn.execute(
            "SELECT id, path FROM tracks WHERE loudness_at IS NULL ORDER BY id LIMIT ?",
            (int(limit) * 4,)).fetchall()
    found: list[tuple[int, str]] = []
    for row in rows:
        path = str(row["path"] or "")
        if path and os.path.isfile(path):
            found.append((int(row["id"]), path))
        if len(found) >= limit:
            break
    return found


def measure_pending(app, limit: int = BATCH, ffmpeg: str | None = None) -> int:
    """Mesure un lot de titres et l’écrit en base ; rend le nombre de titres traités.

    Aucune connexion SQLite n’est tenue pendant ffmpeg : on lit le lot, on ferme, on mesure,
    on rouvre pour écrire. Une mesure ratée pose quand même `loudness_at` (niveau NULL) : un
    fichier illisible ne repasse pas à chaque réveil.
    """
    tool = ffmpeg or (app.tools.get("ffmpeg") if getattr(app, "tools", None) else None)
    if not tool:
        return 0
    batch = pending(app, limit=limit)
    if not batch:
        return 0
    measured = [(track_id, measure(path, tool)) for track_id, path in batch]
    stamp = db.now_iso()
    with app.db() as conn:
        for track_id, loudness in measured:
            conn.execute("UPDATE tracks SET loudness = ?, loudness_at = ? WHERE id = ?",
                         (loudness, stamp, track_id))
    done = sum(1 for _id, loudness in measured if loudness is not None)
    log.info("niveau mesuré pour %d titres (%d sans mesure)", len(measured), len(measured) - done)
    return len(measured)
