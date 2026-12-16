"""Le ménage des caches, une fois par jour (16 décembre 2026, avant la 0.5).

Mesuré sur la vraie bibliothèque après dix jours : `cache/img` (les images distantes servies par
`/api/image`) pesait 536 Mo en 4 171 fichiers, sans aucune purge ; `cache/deezer` gardait 1 192
réponses dont beaucoup expirées ; et 22 dossiers `melos-update-*` (1,8 Go) restaient parce que le
bundle décompressé a des dossiers en lecture seule, que `shutil.rmtree(ignore_errors=True)` ne savait
pas effacer.

Rien de ce que ce module efface n’est une donnée : ce sont des copies qu’un appel réseau refait. La
musique, la base, les pochettes de la bibliothèque et les sauvegardes n’y passent jamais.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger("melos.cache_prune")

# Les images distantes : 200 Mo au plus, et rien qui n’a pas servi depuis soixante jours. Une image
# servie depuis le cache rafraîchit sa date (`touch`), donc l’éviction suit l’usage.
IMAGE_CACHE_MAX_BYTES = 200 * 1024 * 1024
IMAGE_CACHE_MAX_AGE = 60 * 86400


def _files(folder: Path) -> list[tuple[Path, float, int]]:
    out = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return out
    for entry in entries:
        try:
            if entry.is_file(follow_symlinks=False):
                st = entry.stat(follow_symlinks=False)
                out.append((Path(entry.path), st.st_mtime, st.st_size))
        except OSError:
            continue
    return out


def _unlink(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except OSError:
        return False


def prune_images(folder: Path, max_bytes: int = IMAGE_CACHE_MAX_BYTES, max_age: float = IMAGE_CACHE_MAX_AGE,
                 now: float | None = None) -> dict[str, int]:
    """Retire les images trop vieilles, puis les moins récemment servies jusqu’au plafond."""
    now = time.time() if now is None else now
    files = sorted(_files(folder), key=lambda f: f[1])  # le plus ancien d’abord
    removed = freed = 0
    kept: list[tuple[Path, float, int]] = []
    for path, mtime, size in files:
        if path.suffix == ".tmp" and now - mtime > 3600:
            pass  # une écriture coupée : elle part
        elif now - mtime <= max_age:
            kept.append((path, mtime, size))
            continue
        if _unlink(path):
            removed += 1
            freed += size
    total = sum(size for _, _, size in kept)
    for path, _mtime, size in kept:
        if total <= max_bytes:
            break
        if _unlink(path):
            removed += 1
            freed += size
            total -= size
    return {"removed": removed, "freed": freed}


def prune_deezer(folder: Path, now: float | None = None) -> dict[str, int]:
    """Retire les réponses du catalogue expirées : le client les ignore déjà, elles ne servent plus."""
    now = time.time() if now is None else now
    removed = freed = 0
    for path, mtime, size in _files(folder):
        if path.suffix == ".tmp":
            if now - mtime > 3600 and _unlink(path):
                removed += 1
                freed += size
            continue
        if path.suffix != ".json":
            continue
        try:
            with open(path, encoding="utf-8") as f:
                expires = float(json.load(f).get("expires_at") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            expires = 0  # illisible : le client le traite déjà comme absent
        if expires <= now and _unlink(path):
            removed += 1
            freed += size
    return {"removed": removed, "freed": freed}


def prune_all(app) -> dict[str, int]:
    from . import updates

    cache = Path(app.config.cache_dir)
    images = prune_images(cache / "img")
    deezer = prune_deezer(cache / "deezer")
    updates.cleanup_workdirs(app)
    freed = images["freed"] + deezer["freed"]
    if images["removed"] or deezer["removed"]:
        log.info("caches: %d image(s) et %d réponse(s) du catalogue retirées, %d Mo libérés",
                 images["removed"], deezer["removed"], freed // (1024 * 1024))
    return {"images": images["removed"], "deezer": deezer["removed"], "freed": freed}
