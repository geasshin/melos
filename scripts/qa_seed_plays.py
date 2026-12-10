"""Sème des écoutes de QA pour l’accueil par type, sur la bibliothèque fictive de scripts/qa_library.py.

    .venv/bin/python scripts/qa_seed_plays.py <port> <data_dir>

Crée une playlist et un mix personnel, joue des titres dans un album, la playlist, le mix et hors de
tout contexte (une écoute par appel à /api/plays, heures échelonnées), puis met trois titres dans le
Radar (écrit dans la base du dossier de données de QA : le Radar n’a pas de route d’écriture). Ensuite,
`scripts/qa_flow_accueil.js` trouve les six sections et les quatre types de carte. Jamais sur les
données réelles : le dossier doit être un dossier de QA.
"""
import json
import sqlite3
import sys
from pathlib import Path
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = f"http://127.0.0.1:{sys.argv[1]}"
DATA = sys.argv[2]
assert "Application Support/Melos" not in DATA, "jamais les données réelles"


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "Origin": BASE})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


tracks = call("GET", "/api/tracks?limit=200")["items"]
by_album = {}
for t in tracks:
    by_album.setdefault(t["album_id"], []).append(t)
albums = [a for a in by_album if a]
artist_of = {t["artist_id"]: t for t in tracks}

pl = call("POST", "/api/playlists", {"name": "Route de nuit", "track_ids": [t["id"] for t in tracks[:6]]})["playlist"]
mix = call("POST", "/api/custom-mixes", {"name": "Nuits calmes", "artist_ids": list(artist_of)[:2]})["mix"]

now = datetime.now(timezone.utc)
step = [0]


def play(track, context=None):
    step[0] += 1
    at = (now - timedelta(hours=40) + timedelta(minutes=5 * step[0])).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {"track_id": track["id"], "seconds": 60, "completed": True, "played_at": at}
    if context:
        body["context"] = context
    call("POST", "/api/plays", body)


# Du plus ancien au plus récent : deux albums de suite, un titre seul, la playlist, un troisième album,
# le mix personnel, deux titres seuls.
for a in albums[3:5]:
    for t in by_album[a][:3]:
        play(t, {"type": "album", "id": a})
play(by_album[albums[6]][0])
for t in tracks[:4]:
    play(t, {"type": "playlist", "id": pl["id"]})
for t in by_album[albums[1]][:2]:
    play(t, {"type": "album", "id": albums[1]})
mix_tracks = call("GET", f"/api/custom-mixes/{mix['id']}")["tracks"]
for t in mix_tracks[:3]:
    play(t, {"type": "custom-mix", "id": mix["id"]})
play(by_album[albums[7]][1])
play(by_album[albums[2]][2], {"type": "search", "name": "Recherche"})
with sqlite3.connect(Path(DATA) / "melos.db") as conn:
    radar = conn.execute("SELECT id FROM playlists WHERE kind = 'radar'").fetchone()[0]
    for i, t in enumerate(tracks[-3:]):
        conn.execute("INSERT OR IGNORE INTO playlist_tracks (playlist_id, track_id, position, added_at) "
                     "VALUES (?, ?, ?, datetime('now'))", (radar, t["id"], i))
print(json.dumps({"playlist": pl["id"], "mix": mix["id"], "albums": albums}))
