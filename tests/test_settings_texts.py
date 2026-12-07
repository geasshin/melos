"""Textes retirés des Réglages : ils ne doivent revenir nulle part dans l’interface.

C-24 : deux blocs qui ressemblaient à des options sans rien régler (« Mot de passe », « Fermer la
fenêtre garde Melos actif »). C-32i : l’explication de l’outil de téléchargement. C-23 : la règle de
conservation écrite comme si elle ne valait que pour le Radar, alors que `follows.apply_retention`
s’applique à toute écoute sans like ni playlist. Le test lit tout `static/`, pas seulement la vue des
réglages : un texte déplacé ailleurs reste un texte faux.
"""
from __future__ import annotations

from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"

FORBIDDEN = {
    "Mot de passe": "C-24 : Melos n’a pas de mot de passe, le bloc ne réglait rien",
    "garde Melos actif": "C-24 : « Fermer la fenêtre garde Melos actif » ne réglait rien",
    "YouTube change souvent": "C-32i : explication du mécanisme de téléchargement",
    "titre du radar que tu": "C-23 : la règle de conservation ne se limite pas au Radar",
    "n’as pas liké": "C-23 : ancienne formulation de la règle de conservation",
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
