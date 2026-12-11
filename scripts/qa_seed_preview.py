"""Sème un téléchargement « à écouter » pour `qa_flow_preview.js`.

Un job en attente de choix, trois versions proposées, et le fichier audio de la première déjà préparé
dans le dossier de travail : le parcours écoute sans toucher au réseau.

    .venv/bin/python scripts/qa_seed_preview.py <data_dir> <music_dir>
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "tone-a.m4a"
TS = "2026-12-11T18:00:00Z"
CANDIDATES = [
    {"video_id": "aaaaaaaaaaa", "title": "Nuit Claire", "artists": ["Kōji Arata"], "artist": "Kōji Arata",
     "album": "Nuit Claire", "duration": 214, "thumbnail": None, "unverified": True},
    {"video_id": "bbbbbbbbbbb", "title": "Nuit Claire (Live)", "artists": ["Kōji Arata"], "artist": "Kōji Arata",
     "album": "Live", "duration": 230, "thumbnail": None, "unverified": True},
    {"video_id": "ccccccccccc", "title": "Nuit Claire (Clip)", "artists": ["Kōji Arata"], "artist": "Kōji Arata",
     "album": "Clip", "duration": 258, "thumbnail": None, "unverified": True},
]


def seed(data_dir: str | Path, music_dir: str | Path) -> int:
    con = sqlite3.connect(Path(data_dir) / "melos.db")
    con.execute("DELETE FROM downloads WHERE title = 'Nuit Claire'")
    cur = con.execute(
        """INSERT INTO downloads (status, source, title, artist, album, progress, error, candidates,
               ref_duration, created_at, updated_at, liked) VALUES ('choice', 'album', 'Nuit Claire',
               'Kōji Arata', 'Nuit Claire', 0, NULL, ?, 188, ?, ?, 1)""",
        (json.dumps(CANDIDATES, ensure_ascii=False), TS, TS))
    download_id = cur.lastrowid
    assert download_id is not None
    download_id = int(download_id)
    con.commit()
    con.close()

    preview = Path(music_dir) / ".melos-tmp" / "preview"
    preview.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURE, preview / f"{download_id}-aaaaaaaaaaa.m4a")
    return download_id


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: qa_seed_preview.py <data_dir> <music_dir>")
    print(f"téléchargement {seed(sys.argv[1], sys.argv[2])} semé")
