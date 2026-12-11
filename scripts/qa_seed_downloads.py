"""Sème les téléchargements du parcours `qa_flow_downloads.js` dans une base de QA.

Deux réussis, deux échecs avec leur message, une annulation, un choix à deux versions. Les lignes
sont réécrites à chaque appel, pour que le parcours se rejoue sur le même état.

    .venv/bin/python scripts/qa_seed_downloads.py <scratch>/data
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

TS = "2026-12-11T16:00:00Z"

ROWS = [
    ("done", "album", "Titre réussi", "Les Pierres Bleues", "Premier Disque", 1.0, None, None),
    ("done", "search", "Autre réussi", "Hélène Marais", "Brume", 1.0, None, None),
    ("error", "album", "Version introuvable", "Kōji Arata", "Nuit Claire", 0.0,
     "Version introuvable : l’original dure 4 min 00, et aucune version vérifiable n’est disponible. Rien n’a été gardé.", None),
    ("error", "search", "Vérification demandée", "Lune Basse", "Lune", 0.0,
     "Le téléchargement demande une vérification. Réessaie plus tard ou mets à jour yt-dlp dans les réglages.", None),
    ("cancelled", "spotify", "Annulé en route", "Les Pierres Bleues", "Deuxième", 0.0, None, None),
    ("choice", "album", "Deux versions se ressemblent", "Kōji Arata", "Nuit Claire", 0.0, None, json.dumps([
        {"video_id": "aaaaaaaaaaa", "title": "Nuit Claire", "artists": ["Kōji Arata"], "album": "Nuit Claire",
         "duration": 214, "thumbnail": None},
        {"video_id": "bbbbbbbbbbb", "title": "Nuit Claire (Live)", "artists": ["Kōji Arata"], "album": "Live",
         "duration": 230, "thumbnail": None},
    ], ensure_ascii=False)),
]


def seed(data_dir: str | Path) -> int:
    db = Path(data_dir) / "melos.db"
    con = sqlite3.connect(db)
    con.execute("DELETE FROM downloads")
    for status, source, title, artist, album, progress, error, candidates in ROWS:
        con.execute(
            """INSERT INTO downloads (status, source, title, artist, album, progress, error, candidates,
                   created_at, updated_at, liked) VALUES (?,?,?,?,?,?,?,?,?,?,0)""",
            (status, source, title, artist, album, progress, error, candidates, TS, TS))
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM downloads").fetchone()[0]
    con.close()
    return total


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: qa_seed_downloads.py <data_dir>")
    print(f"{seed(sys.argv[1])} téléchargements semés")
