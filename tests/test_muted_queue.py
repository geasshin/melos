"""Un titre masqué dans la file de lecture (décision du 9 décembre 2026, option B).

La règle vit dans `static/js/muted.js`, que `player.js` appelle pour toute lecture : un titre masqué
ne part que s’il a été choisi lui-même. On charge le module dans Node et on lui donne les cas réels :
le bouton « Lire » d’un album, un clic sur une ligne masquée au milieu, la lecture au hasard,
« Lire ensuite » d’un album ou d’un titre seul, et le passage au titre suivant.

Le câblage dans les écrans (quel bouton passe `chosen`) est relevé par scripts/qa_flow_mute.js.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "static" / "js" / "muted.js"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="Node absent")


def _call(fn: str, *args):
    script = (
        "const m = await import(process.argv[1]);"
        "const args = JSON.parse(process.argv[2]);"
        f"console.log(JSON.stringify(m.{fn}(...args)));"
    )
    res = subprocess.run([str(NODE), "--input-type=module", "-e", script, MODULE.as_uri(), json.dumps(args)],
                         capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def _album(*muted: int) -> list[dict]:
    """Un album de six titres, numérotés 1 à 6 ; `muted` liste ceux qui sont masqués."""
    return [{"id": n, "muted": n in muted} for n in range(1, 7)]


def _ids(result) -> list[int]:
    return [t["id"] for t in (result["tracks"] if isinstance(result, dict) else result)]


def test_play_button_skips_muted_tracks_and_starts_on_the_first_kept():
    out = _call("pickQueue", _album(1, 4), 0, False)
    assert _ids(out) == [2, 3, 5, 6]
    assert out["start"] == 0


def test_a_clicked_muted_line_plays_then_the_album_goes_on_in_order():
    out = _call("pickQueue", _album(4, 6), 3, True)      # la ligne 4, masquée, cliquée
    assert _ids(out) == [1, 2, 3, 4, 5]                  # 6 reste masqué, l’ordre de l’album tient
    assert out["tracks"][out["start"]]["id"] == 4
    assert out["tracks"][out["start"]]["picked"] is True


def test_a_clicked_kept_line_skips_the_muted_ones():
    out = _call("pickQueue", _album(2), 2, True)
    assert _ids(out) == [1, 3, 4, 5, 6]
    assert out["tracks"][out["start"]]["id"] == 3


def test_an_album_entirely_muted_still_plays_when_asked():
    out = _call("pickQueue", _album(1, 2, 3, 4, 5, 6), 0, False)
    assert _ids(out) == [1, 2, 3, 4, 5, 6]


def test_shuffle_and_play_next_of_a_collection_drop_muted_tracks():
    assert _ids(_call("withoutMuted", _album(3, 5))) == [1, 2, 4, 6]


def test_play_next_on_a_single_muted_track_is_a_choice_and_keeps_it():
    out = _call("withoutMuted", [{"id": 9, "muted": True}])
    assert _ids(out) == [9] and out[0]["picked"] is True


def test_the_next_track_skips_a_muted_one_unless_it_was_chosen():
    assert _call("passable", {"id": 1, "muted": True}, False) is False
    assert _call("passable", {"id": 1, "muted": True, "picked": True}, False) is True
    assert _call("passable", {"id": 1, "muted": True}, True) is True       # le titre en cours
    assert _call("passable", {"id": 1, "muted": False}, False) is True


def test_the_player_routes_every_queue_through_the_rule():
    """Le module ne protège rien s’il n’est pas appelé : chaque entrée de la file passe par lui."""
    src = (ROOT / "static" / "js" / "player.js").read_text(encoding="utf-8")
    assert "pickQueue(tracks, start, chosen)" in src
    assert src.count("withoutMuted(") >= 3                # aléatoire, lire ensuite, ajouter à la file
    assert "passable(q[i], i === from)" in src
