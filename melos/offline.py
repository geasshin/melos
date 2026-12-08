"""La musique gardée sur un appareil (chantier « hors ligne sur l’iPhone », I2 à I7).

Le téléphone garde lui-même ses fichiers (stockage du site, voir `static/js/offline.js`). Le Mac ne
sert ici qu’à deux choses :

- dire, avant le transfert, ce que pèse ce qu’on va mettre sur l’appareil (`sizes_for`,
  `library_items`) : la taille annoncée, et la taille attendue qui refuse un fichier incomplet ;
- garder un témoin de ce que chaque appareil a gardé (`device_record`, `save_device`). Les données
  d’un site peuvent être effacées d’un coup (Safari, retrait de l’icône) : sans témoin hors de
  l’appareil, rien ne permettrait de constater au lancement que la musique a disparu.

Le témoin est un fichier JSON du dossier de données, réécrit d’un bloc (fichier temporaire puis
`os.replace`) : aucune table, donc aucune migration.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import models
from .http import HttpError

# Une collection gardée : un album, une playlist, un mix, la sélection, ou toute la bibliothèque.
KINDS = {"album", "playlist", "mix", "custom-mix", "selection", "library"}
MAX_IDS = 20000           # au-delà, ce n’est plus une bibliothèque personnelle
MAX_COLLECTIONS = 2000
MAX_NAME = 80
DEVICES_FILE = "offline-devices.json"

_lock = threading.Lock()


def _size(path: str | None) -> int | None:
    if not path:
        return None
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _with_sizes(conn, where: str, params: list[Any], order: str, music_dir) -> list[dict]:
    """Les Track demandés, chacun avec la taille réelle de son fichier (`null` s’il a disparu)."""
    rows = conn.execute(models.TRACK_SELECT + f" WHERE {where} ORDER BY {order}", params).fetchall()
    items = []
    for r in rows:
        track = models.track_json(r, music_dir)
        track["size"] = _size(r["path"])
        items.append(track)
    return items


def _total(items: list[dict]) -> int:
    return sum(t["size"] or 0 for t in items)


def parse_ids(value: Any) -> list[int]:
    if not isinstance(value, list) or len(value) > MAX_IDS:
        raise HttpError(422, "La liste de titres est invalide.", "ids_invalid")
    ids: list[int] = []
    for v in value:
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise HttpError(422, "La liste de titres est invalide.", "ids_invalid")
        ids.append(v)
    return list(dict.fromkeys(ids))


def sizes_for(app, ids: list[int]) -> dict:
    """Les titres demandés, dans l’ordre reçu, avec leur taille ; les inconnus dans `missing`."""
    found: dict[int, dict] = {}
    with app.db() as conn:
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            marks = ",".join("?" * len(chunk))
            for t in _with_sizes(conn, f"t.id IN ({marks})", chunk, "t.id", app.music_dir()):
                found[t["id"]] = t
    items = [found[i] for i in ids if i in found]
    missing = [i for i in ids if i not in found]
    return {"items": items, "missing": missing, "bytes": _total(items)}


def library_items(app) -> dict:
    """Toute la bibliothèque (les titres aimés), dans l’ordre de la bibliothèque, avec sa taille."""
    with app.db() as conn:
        items = _with_sizes(conn, "t.liked = 1", [], "t.title COLLATE NOCASE, t.id", app.music_dir())
    return {"items": items, "bytes": _total(items)}


# ------------------------------------------------------------------ le témoin de chaque appareil
def _devices_path(app) -> Path:
    return Path(app.config.data_dir) / DEVICES_FILE


def _read_devices(app) -> dict:
    try:
        data = json.loads(_devices_path(app).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _device_name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 40:
        raise HttpError(422, "Le nom de l’appareil est invalide.", "device_name_invalid")
    return value.strip()


def device_record(app, name: Any) -> dict | None:
    return _read_devices(app).get(_device_name(name))


def _collection(value: Any) -> dict:
    if not isinstance(value, dict):
        raise ValueError
    key, kind = value.get("key"), value.get("kind")
    if not isinstance(key, str) or not key or len(key) > 60 or kind not in KINDS:
        raise ValueError
    ref = value.get("id")
    if ref is not None and (isinstance(ref, bool) or not isinstance(ref, (int, str)) or len(str(ref)) > 40):
        raise ValueError
    name = value.get("name")
    if name is not None and not isinstance(name, str):
        raise ValueError
    track_ids = value.get("track_ids") or []
    if not isinstance(track_ids, list) or len(track_ids) > MAX_IDS:
        raise ValueError
    if any(isinstance(i, bool) or not isinstance(i, int) or i <= 0 for i in track_ids):
        raise ValueError
    return {"key": key, "kind": kind, "id": ref, "name": (name or "")[:MAX_NAME], "track_ids": track_ids}


def save_device(app, body: Any) -> dict | None:
    """Remplace le témoin d’un appareil. Une liste vide efface ce qu’il disait (rien n’est gardé)."""
    if not isinstance(body, dict):
        raise HttpError(422, "Le témoin de l’appareil est invalide.", "device_invalid")
    name = _device_name(body.get("name"))
    collections = body.get("collections")
    track_count, size = body.get("track_count", 0), body.get("bytes", 0)
    try:
        if not isinstance(collections, list) or len(collections) > MAX_COLLECTIONS:
            raise ValueError
        cleaned = [_collection(c) for c in collections]
        for n in (track_count, size):
            if isinstance(n, bool) or not isinstance(n, int) or n < 0:
                raise ValueError
    except ValueError:
        raise HttpError(422, "Le témoin de l’appareil est invalide.", "device_invalid")
    record = {"name": name, "collections": cleaned, "track_count": track_count, "bytes": size,
              "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with _lock:
        devices = _read_devices(app)
        if cleaned or track_count:
            devices[name] = record
        else:
            devices.pop(name, None)
        path = _devices_path(app)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(devices, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    return record if (cleaned or track_count) else None
