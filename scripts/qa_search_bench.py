"""Banc de mesure de la recherche : un morceau réel → le premier candidat est-il le bon ?

    .venv/bin/python scripts/qa_search_bench.py [--tracks fichier.json] [--json sortie.json]

Chaque ligne du fichier de morceaux est `{"artiste": ..., "titre": ..., "album": ...}`. Le script fait
exactement ce que fait l'application : recherche Deezer pour la référence (durée, album), recherche
YouTube Music, score déterministe. Puis il juge le premier candidat :

- juste : le titre commence par le titre attendu, l'artiste est présent, la durée est à ±3 s, et
  aucun marqueur de mauvaise version n'est levé ;
- radio edit : même morceau dans une version raccourcie, signalé par le score (ce n'est pas une
  erreur de recherche, c'est une version différente) ;
- faux : ni le titre, ni l'artiste, ni la durée ne concordent.

Sert de preuve pour la roadmap (point 1.1) : il doit rester reproductible, réseau compris. Aucune
écriture dans la bibliothèque, cache Deezer dans un dossier jetable.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from melos import scoring  # noqa: E402
from melos.deezer import DeezerClient  # noqa: E402
from melos.models import name_key  # noqa: E402
from melos.ytmusic import YTMusicClient  # noqa: E402

DEFAULT_TRACKS = Path(__file__).resolve().parent / "qa_search_tracks.json"
DURATION_TOLERANCE = 3.0


def _verdict(candidate: dict, artist: str, title: str, ref_duration: float | None) -> str:
    # Le titre attendu doit apparaître dans le titre du candidat : YouTube Music préfixe parfois
    # (« Θ. Macarena ») ou suffixe (« DKR (Bonus Track) ») sans que ce soit une autre version.
    key_title = name_key(title)
    cand_key = name_key(candidate.get("title") or "")
    # Un titre court (« DKR ») doit ouvrir le titre du candidat ; un titre long peut être précédé
    # (« Θ. Macarena ») ou suivi (« DKR (Bonus Track) »).
    same_title = bool(key_title) and key_title in cand_key and (
        len(key_title) >= 4 or cand_key.startswith(key_title))
    names = [candidate.get("artist") or "", *(candidate.get("artists") or [])]
    same_artist = any(name_key(artist) in name_key(name) for name in names if name)
    duration = candidate.get("duration")
    same_duration = (ref_duration is None or duration is None
                     or abs(float(duration) - float(ref_duration)) <= DURATION_TOLERANCE)
    if same_title and same_artist and same_duration:
        return "radio edit" if candidate.get("flags") else "juste"
    return "faux"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tracks", type=Path, default=DEFAULT_TRACKS)
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--sleep", type=float, default=0.3)
    args = parser.parse_args(argv)

    tracks = json.loads(args.tracks.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="melos-bench-") as cache:
        deezer = DeezerClient(Path(cache))
        youtube = YTMusicClient()
        rows: list[dict[str, Any]] = []
        for entry in tracks:
            artist, title = entry["artiste"], entry["titre"]
            query = f"{artist} {title}"
            reference = None
            try:
                hits = deezer.search_track(query, limit=5)
                reference = next((h for h in hits if name_key(artist) in name_key(h.get("artist") or "")),
                                 hits[0] if hits else None)
            except Exception as exc:  # réseau : on note et on continue
                rows.append({"morceau": query, "erreur": f"deezer: {exc}"[:140]})
                continue
            ref_duration = (reference or {}).get("duration")
            ref_album = (reference or {}).get("album")
            try:
                candidates = youtube.search_songs(query, limit=args.limit)
            except Exception as exc:
                rows.append({"morceau": query, "erreur": f"youtube: {exc}"[:140]})
                continue
            ranked = scoring.rank(candidates, query, title=title, artist=artist,
                                  ref_duration=ref_duration, ref_album=ref_album)
            top = ranked[0] if ranked else {}
            rows.append({
                "morceau": query,
                "reference_deezer": {"titre": (reference or {}).get("title"),
                                     "duree": ref_duration, "album": ref_album},
                "verdict": _verdict(top, artist, title, ref_duration),
                "premier": {"titre": top.get("title"), "artiste": top.get("artist"),
                            "duree": top.get("duration"), "score": top.get("score"),
                            "flags": top.get("flags")},
                "choix_demande": scoring.needs_choice(ranked),
                "candidats": len(ranked),
            })
            time.sleep(max(0.0, args.sleep))

    counts: dict[str, int] = {}
    for row in rows:
        key = "erreur" if row.get("erreur") else str(row.get("verdict", "faux"))
        counts[key] = counts.get(key, 0) + 1
    for row in rows:
        if row.get("erreur"):
            print(f"ERREUR {row['morceau']}: {row['erreur']}")
            continue
        top = row["premier"]
        mark = {"juste": "OK ", "radio edit": "EDIT", "faux": "NON"}.get(str(row.get("verdict")), "NON")
        print(f"{mark} {row['morceau'][:40]:42} ref={str(row['reference_deezer']['duree']):>4} "
              f"1er={str(top['duree']):>4} {str(top['titre'])[:34]:36} score={top['score']} {top['flags']}")
    total = len(rows)
    good = counts.get("juste", 0)
    edits = counts.get("radio edit", 0)
    print(f"\n{total} morceaux | premier juste {good} | radio edit {edits} | faux {counts.get('faux', 0)}"
          f" | erreurs {counts.get('erreur', 0)} | acceptables {good + edits}")
    if args.json:
        args.json.write_text(json.dumps({"comptes": counts, "lignes": rows}, ensure_ascii=False, indent=1),
                             encoding="utf-8")
    return 0 if counts.get("faux", 0) == 0 and counts.get("erreur", 0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
