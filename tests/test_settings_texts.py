"""Textes retirés de l’interface : ils ne doivent revenir nulle part.

C-24 : deux blocs qui ressemblaient à des options sans rien régler (« Mot de passe », « Fermer la
fenêtre garde Melos actif »). C-32i : l’explication de l’outil de téléchargement. C-23 : la règle de
conservation écrite comme si elle ne valait que pour le Radar, alors que `follows.apply_retention`
s’applique à toute écoute sans like ni playlist. C-18 : cinq sous-textes qui documentaient le
mécanisme (fiche artiste, mix du jour, Bibliothèque vide, import CSV, Sauvegarde). Audit du 9 décembre
2026 : l’état vide du Radar parlait encore de « suivre » alors qu’on aime un artiste d’un cœur sur sa
fiche. Le test lit tout `static/`, pas seulement la vue des réglages : un texte déplacé ailleurs reste
un texte faux.
"""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"

FORBIDDEN = {
    "Mot de passe": "C-24 : Melos n’a pas de mot de passe, le bloc ne réglait rien",
    "garde Melos actif": "C-24 : « Fermer la fenêtre garde Melos actif » ne réglait rien",
    "YouTube change souvent": "C-32i : explication du mécanisme de téléchargement",
    "titre du radar que tu": "C-23 : la règle de conservation ne se limite pas au Radar",
    "n’as pas liké": "C-23 : ancienne formulation de la règle de conservation",
    "Ses nouvelles sorties arrivent dans Radar": "C-18 : la fiche artiste documentait le Radar",
    "renouvelé chaque matin": "C-18 : le mix du jour expliquait son renouvellement",
    "Cherche un titre pour le télécharger": "C-18 : l’état vide de la Bibliothèque documentait les trois chemins",
    "Un export Exportify, TuneMyMusic ou Soundiiz": "C-18 : l’import CSV nommait des services tiers",
    "Une sauvegarde copie la base": "C-18 : la vue Sauvegarde décrivait le contenu de l’archive",
    "Cherche un titre : le Mac": "R6 : l’état vide de la Bibliothèque expliquait le téléchargement",
    "plus de 30 secondes": "R6 : l’Historique documentait sa règle d’inscription",
    "les imports Spotify et les nouveautés": "R6 : les Téléchargements nommaient leurs sources",
    "L’interface ne supprime aucun fichier": "R6 : faux depuis la corbeille (A5), et explication du mécanisme",
    "l’Opus et l’Ogg sont ignorés": "R6 : la feuille d’import listait les formats",
    "capot fermé, le Mac dort": "D7 : l’écran « Sur cet iPhone » n’a aucun texte de consigne",
    "Ce qui est ici se joue sans réseau": "D7 : l’écran « Sur cet iPhone » n’a aucun texte de consigne",
    "Melos proposera alors de la remettre": "D7 : l’écran « Sur cet iPhone » n’a aucun texte de consigne",
    "En attente du Mac": "D7 : un transfert arrêté se dit « Transfert interrompu », sans nommer la cause",
}

# Noms de services qui n’ont rien à faire dans les Réglages (règle « on est chez soi »).
# Spotify (l’objet manipulé par l’import), Tailscale (le réseau que l’utilisateur installe) et
# yt-dlp (version d’un outil qu’on met à jour) sont les exceptions admises.
SERVICES = ("YouTube", "Deezer", "Apple Music")


def _ui_files():
    for path in sorted(STATIC.rglob("*")):
        if path.suffix in {".js", ".html", ".css", ".mjs"} and "vendor" not in path.parts:
            yield path


def test_removed_settings_texts_are_gone_everywhere():
    hits = []
    for path in _ui_files():
        text = path.read_text(encoding="utf-8")
        for phrase, why in FORBIDDEN.items():
            if phrase in text:
                hits.append(f"{path.relative_to(STATIC)} : « {phrase} » ({why})")
    assert not hits, "\n".join(hits)


def test_settings_view_names_no_streaming_service():
    text = (STATIC / "js" / "views" / "settings.js").read_text(encoding="utf-8")
    named = [name for name in SERVICES if name in text]
    assert not named, f"settings.js nomme {named}"


def test_the_radar_empty_state_matches_the_radar_page():
    """L’état vide de la playlist Radar décrit le geste réel, comme `#/radar` (audit du 9 décembre).

    L’ancienne phrase, qui parlait de « suivre », est refusée par un motif : elle n’existe nulle part
    dans les vues, pas même dans ce test, et `grep` ne la retrouve pas.
    """
    hits = [str(path.relative_to(STATIC)) for path in _ui_files()
            if re.search(r"Suis\s+des\s+artistes", path.read_text(encoding="utf-8"))]
    assert not hits, "l’état vide du Radar parle encore de suivre : " + ", ".join(hits)
    playlist = (STATIC / "js" / "views" / "playlist.js").read_text(encoding="utf-8")
    radar = (STATIC / "js" / "views" / "radar.js").read_text(encoding="utf-8")
    phrase = "Aime un artiste depuis sa page."
    assert phrase in playlist, "l’état vide de la playlist Radar ne décrit plus le geste réel"
    assert phrase in radar, "les deux écrans du Radar ne disent plus la même chose"
