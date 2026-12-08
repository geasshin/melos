"""L’ordre des menus ⋯ (décision D8 du 8 décembre 2026).

Une seule règle, tenue par `static/js/menu-order.js` : écouter, garder, aller ailleurs, modifier,
exporter, puis l’action destructive, seule et dernière, derrière un trait. Deux façons de la casser,
deux contrôles :

- la règle elle-même (le rangement) : on charge le module dans Node et on lui donne chaque menu réel
  dans un ordre mélangé ;
- une entrée qui échappe à la règle : chaque entrée de menu ⋯ écrite dans les vues doit déclarer son
  groupe, et un nouveau menu doit être inscrit ici.

Le rendu réel, ouvert au doigt et à la souris, est relevé par scripts/qa_flow_menus.js.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "static" / "js"
GROUPS = ["play", "keep", "go", "edit", "export", "danger"]

# Les fichiers qui ouvrent un menu ⋯ rangé par groupes, et ceux qui ouvrent un menu de choix (ordre écrit).
GROUPED = {
    "sheets.js", "offline.js", "panel.js", "views/album.js", "views/playlist.js", "views/mix.js",
    "views/custom-mix.js", "views/artist.js", "views/deezer-album.js",
}
CHOICE = {"actions.js", "views/history.js"}

NODE = shutil.which("node")


def _arrange(menus: dict[str, list]) -> dict[str, list]:
    """Passe chaque menu par arrange() dans Node ; une entrée rendue est son libellé, un trait vaut '-'."""
    script = (
        "const m = await import(process.argv[1]);"
        "const menus = JSON.parse(process.argv[2]);"
        "const out = {};"
        "for (const [k, items] of Object.entries(menus)) out[k] = m.arrange(items).map((x) => x === '-' ? '-' : x.label);"
        "console.log(JSON.stringify(out));"
    )
    res = subprocess.run(
        [str(NODE), "--input-type=module", "-e", script, (JS / "menu-order.js").as_uri(), json.dumps(menus)],
        capture_output=True, text=True, check=True,
    )
    return json.loads(res.stdout)


def _item(label, group, danger=False):
    d = {"label": label, "group": group}
    if danger:
        d["danger"] = True
    return d


# Les menus réels, entrées dans l’ordre où une vue pourrait les écrire (le désordre d’avant D8 compris).
ALBUM = [
    _item("Lecture aléatoire", "play"), _item("Mettre sur l’iPhone", "keep"), _item("Corriger l’album", "edit"),
    _item("Changer la pochette…", "edit"), _item("Supprimer l’album…", "danger", True), _item("Lire ensuite", "play"),
    _item("Ajouter à la file d’attente", "play"), _item("Ajouter à une playlist…", "play"),
    _item("Exporter en M3U", "export"), _item("Aller à l’artiste", "go"),
]
TRACK = [
    _item("Supprimer de la bibliothèque…", "danger", True), _item("Aller à l’album", "go"), _item("Liker", "edit"),
    _item("Lire ensuite", "play"), _item("Paroles", "go"), _item("Mettre sur l’iPhone", "keep"),
    _item("Corriger les informations", "edit"), _item("Ajouter à la file d’attente", "play"),
]
PLAYLIST = [
    _item("Renommer…", "edit"), _item("Supprimer la playlist…", "danger", True), _item("Exporter en CSV", "export"),
    _item("Ajouter à la file d’attente", "play"), _item("Mettre sur l’iPhone", "keep"),
]


@pytest.mark.skipif(NODE is None, reason="Node absent")
def test_every_menu_follows_one_order():
    out = _arrange({"album": ALBUM, "track": TRACK, "playlist": PLAYLIST})
    assert out["album"] == [
        "Lecture aléatoire", "Lire ensuite", "Ajouter à la file d’attente", "Ajouter à une playlist…",
        "Mettre sur l’iPhone", "-", "Aller à l’artiste", "-", "Corriger l’album", "Changer la pochette…",
        "Exporter en M3U", "-", "Supprimer l’album…",
    ]
    assert out["track"] == [
        "Lire ensuite", "Ajouter à la file d’attente", "Mettre sur l’iPhone", "-", "Aller à l’album", "Paroles",
        "-", "Liker", "Corriger les informations", "-", "Supprimer de la bibliothèque…",
    ]
    assert out["playlist"] == [
        "Ajouter à la file d’attente", "Mettre sur l’iPhone", "-", "Renommer…", "Exporter en CSV", "-",
        "Supprimer la playlist…",
    ]


@pytest.mark.skipif(NODE is None, reason="Node absent")
def test_destructive_entry_is_last_and_alone_behind_a_line():
    out = _arrange({"album": ALBUM, "track": TRACK, "playlist": PLAYLIST})
    danger = {"Supprimer l’album…", "Supprimer de la bibliothèque…", "Supprimer la playlist…"}
    for name, items in out.items():
        assert items[-1] in danger, name
        assert items[-2] == "-", name
        assert sum(1 for x in items if x in danger) == 1, name


@pytest.mark.skipif(NODE is None, reason="Node absent")
def test_empty_groups_leave_no_line_and_choice_menus_keep_their_order():
    out = _arrange({
        "mix": [_item("Mettre sur l’iPhone", "keep"), _item("Ajouter à la file d’attente", "play")],
        "catalogue": [_item("Aller à l’artiste", "go"), _item("Ouvrir l’album", "go")],
        "only-danger": [_item("Supprimer", "danger", True)],
        "choice": [{"label": "Nouvelle playlist"}, {"label": "Nouveau mix"}, "-", {"label": "Importer de Spotify"}],
    })
    assert out["mix"] == ["Ajouter à la file d’attente", "Mettre sur l’iPhone"]
    assert out["catalogue"] == ["Aller à l’artiste", "Ouvrir l’album"]
    assert out["only-danger"] == ["Supprimer"]
    assert out["choice"] == ["Nouvelle playlist", "Nouveau mix", "-", "Importer de Spotify"]
    for items in out.values():
        assert items[0] != "-" and items[-1] != "-"
        assert all(not (a == b == "-") for a, b in zip(items, items[1:]))


def _menu_files() -> set[str]:
    found = set()
    for p in JS.rglob("*.js"):
        if "vendor" in p.parts:
            continue
        if "openSheet('menu'" in p.read_text(encoding="utf-8"):
            found.add(p.relative_to(JS).as_posix())
    return found


def test_every_menu_is_known_here():
    # Un nouveau menu ⋯ s’inscrit dans GROUPED (rangé par la règle) ou dans CHOICE (menu de choix).
    unknown = sorted(_menu_files() - GROUPED - CHOICE)
    assert not unknown, f"menus à classer dans tests/test_menu_order.py : {unknown}"


ENTRY = re.compile(r"\{ (?:group: '(\w+)', )?icon: ")


def test_every_menu_entry_declares_its_group():
    missing = []
    for rel in sorted(GROUPED):
        text = (JS / rel).read_text(encoding="utf-8")
        for n, line in enumerate(text.splitlines(), 1):
            for m in ENTRY.finditer(line):
                if m.group(1) not in GROUPS:
                    missing.append(f"{rel}:{n}")
    assert not missing, f"entrées de menu sans groupe connu : {missing}"


DESTRUCTIVE = re.compile(r"label: '(?:Supprimer|Effacer)")


def test_a_delete_entry_is_always_marked_destructive():
    # Une entrée « Supprimer… » écrite sans `danger: true` serait rangée avec les autres, au milieu du
    # menu : c'est le défaut que D8 corrige, il ne doit pas revenir par une nouvelle entrée.
    bad = []
    for rel in sorted(GROUPED):
        for n, line in enumerate((JS / rel).read_text(encoding="utf-8").splitlines(), 1):
            if DESTRUCTIVE.search(line) and not ("danger: true" in line and "group: 'danger'" in line):
                bad.append(f"{rel}:{n}")
    assert not bad, f"entrée de suppression sans le groupe danger : {bad}"


def test_only_the_last_group_is_destructive():
    # « danger » se déclare avec son groupe : une entrée rouge ailleurs qu’en bas casserait la règle.
    bad = []
    for rel in sorted(GROUPED):
        for n, line in enumerate((JS / rel).read_text(encoding="utf-8").splitlines(), 1):
            if "danger: true" in line and "group: 'danger'" not in line:
                bad.append(f"{rel}:{n}")
    assert not bad, f"entrée destructive hors du groupe danger : {bad}"
