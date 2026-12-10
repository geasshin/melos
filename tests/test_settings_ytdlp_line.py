"""La ligne yt-dlp de Réglages › Avancé : un état en français, aucun numéro de version.

Décision d'Aurélien du 10 décembre 2026 : le numéro disparaît de l'écran. Il s'affichait deux fois,
dans deux écritures de la même version (« 2026.12.06 » au titre, « 2026.12.6 » dans le message du
travail terminé), et le message demandait une relance alors que le serveur répondait
`restart_required: false` et que le bouton proposait « Mettre à jour ». Le titre dit désormais ce
que l'outil fait (« Moteur de téléchargement »), le sous-titre dit l'état sans chiffre, et la relance
ne s'écrit que si `restart_required` est vrai : le message d'un travail terminé est un souvenir, pas
un ordre.

`ytdlpLine()` est la fonction pure que `views/settings.js` appelle pour composer la ligne. Le test
l'extrait entre ses marqueurs et la charge dans Node, comme `test_menu_order.py` le fait pour
`menu-order.js` ; il rend ensuite le texte de la section (titre, sous-titre, bouton) pour les deux
états et refuse toute graphie de version. Le rendu réel à 402 px se lit dans
`scripts/qa_flow_ytdlp.js`.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_JS = ROOT / "static" / "js" / "views" / "settings.js"
START = "// >8> ytdlp-line"
END = "// <8< ytdlp-line"
NODE = shutil.which("node")

# Un numéro de version datée, quelle que soit son écriture : 2026.12.06 comme 2026.12.6.
VERSION = re.compile(r"\b\d{4}\.\d{1,3}\.\d{1,3}\b")
# Le message exact mesuré le 10 décembre : il réclamait une relance pour une release déjà chargée.
STALE = "Relance Melos pour utiliser yt-dlp 2026.12.6."


def _source() -> str:
    text = SETTINGS_JS.read_text(encoding="utf-8")
    assert START in text and END in text, "les marqueurs de ytdlpLine ont disparu de settings.js"
    return text[text.index(START) + len(START):text.index(END)]


def _render(tmp_path: Path, y: dict, verified: str = "", updated: str = "") -> dict:
    """Charge ytdlpLine() dans Node et rend la ligne pour ce que le serveur renvoie."""
    assert NODE is not None, "Node absent"
    module = tmp_path / "ytdlp-line.mjs"
    module.write_text(_source(), encoding="utf-8")
    script = (
        "const m = await import(process.argv[1]);"
        "console.log(JSON.stringify(m.ytdlpLine(JSON.parse(process.argv[2]), process.argv[3], process.argv[4])));"
    )
    res = subprocess.run(
        [NODE, "--input-type=module", "-e", script, module.as_uri(), json.dumps(y), verified, updated],
        capture_output=True, text=True, check=True,
    )
    return json.loads(res.stdout)


def _section(line: dict) -> str:
    """Le texte visible de la ligne, dans l'ordre : titre, sous-titre, bouton."""
    parts = [line.get("title", ""), line.get("sub", ""), line.get("action", "")]
    return "\n".join(part for part in parts if part)


def _ytdlp(restart: bool, **fields) -> dict:
    return {"version": "2026.12.06", "installed": "2026.12.06", "restart_required": restart,
            "last_update_at": None, **fields}


@pytest.mark.skipif(NODE is None, reason="Node absent")
def test_restart_not_required_drops_the_stale_message_and_every_version(tmp_path):
    """`restart_required: false` : l'état se lit « à jour, vérifié quand », sans relance ni chiffre.

    Le serveur renvoie encore le message d'un travail terminé qui réclamait une relance dans l'autre
    écriture de la version. La ligne ne le reprend pas : elle suit l'état, pas le souvenir.
    """
    job = {"status": "done", "message": STALE, "finished_at": "2026-12-10T20:00:00"}
    line = _render(tmp_path, _ytdlp(False, job=job), verified="aujourd’hui")
    text = _section(line)

    assert line["title"] == "Moteur de téléchargement"
    assert line["sub"] == "À jour, vérifié aujourd’hui."
    assert line["action"] == "Mettre à jour"
    assert not re.search(r"relanc", text, re.I), f"la ligne demande encore une relance : {text!r}"
    assert not VERSION.search(text), f"un numéro de version est resté à l’écran : {text!r}"


@pytest.mark.skipif(NODE is None, reason="Node absent")
def test_restart_required_says_it_and_still_shows_no_version(tmp_path):
    """`restart_required: true` : la phrase le dit, le bouton le propose, aucun chiffre ne l'accompagne."""
    job = {"status": "done", "message": STALE, "finished_at": "2026-12-10T20:00:00"}
    line = _render(tmp_path, _ytdlp(True, installed="2026.12.07", job=job), verified="aujourd’hui")
    text = _section(line)

    assert line["title"] == "Moteur de téléchargement"
    assert line["sub"] == "Mise à jour installée, relance Melos pour l’utiliser."
    assert line["action"] == "Relancer Melos"
    assert re.search(r"relance", line["sub"]), line["sub"]
    assert not VERSION.search(text), f"un numéro de version est resté à l’écran : {text!r}"


@pytest.mark.skipif(NODE is None, reason="Node absent")
@pytest.mark.parametrize("y, verified, updated, sub", [
    (_ytdlp(False, job={"status": "running", "message": "Mise à jour de yt-dlp…"}),
     "", "", "Mise à jour en cours…"),
    (_ytdlp(False, job={"status": "error", "message": "PyPI ne répond pas. Réessaie plus tard."}),
     "", "", "PyPI ne répond pas. Réessaie plus tard."),
    (_ytdlp(False, job={"status": "interrupted"}), "", "", "Mise à jour interrompue."),
    (_ytdlp(False), "", "", ""),
    (_ytdlp(False, last_update_at="2026-12-09T20:00:00"), "", "hier", "Mis à jour hier."),
    (_ytdlp(False), "7 déc. 2026", "", "À jour, vérifié le 7 déc. 2026."),
])
def test_every_other_state_stays_a_french_sentence_without_a_number(tmp_path, y, verified, updated, sub):
    """Course, erreur, interruption, jamais vérifié, installé : mêmes règles, aucune version écrite."""
    line = _render(tmp_path, y, verified=verified, updated=updated)
    assert line["sub"] == sub
    assert line["title"] == "Moteur de téléchargement"
    assert not VERSION.search(_section(line)), _section(line)


def test_the_view_renders_this_line_and_no_payload_version():
    """La vue passe par ytdlpLine(), et ne lit nulle part la version de yt-dlp."""
    text = SETTINGS_JS.read_text(encoding="utf-8")
    assert "y.version" not in text, "settings.js écrit encore la version de yt-dlp"
    component = text[text.index("function YtDlp("):text.index("function AdvancedPage(")]
    assert "ytdlpLine(" in component, "le composant ne compose pas sa ligne avec la fonction testée"
    assert "yt-dlp " not in component, "le composant écrit encore le nom de l’outil et son numéro"
