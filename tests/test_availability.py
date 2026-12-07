"""La disponibilité d’un titre : un constat d’absence ne condamne pas un morceau pour toujours.

`melos/availability.py` retient qu’une recherche n’a ramené aucune version d’un morceau, pour que la
ligne s’affiche grisée au lieu de proposer une lecture qui échouera. Le constat expire après
`TTL_DAYS` jours : la règle a deux moitiés, et les deux se prouvent ici.

    Un titre constaté indisponible n’est pas reproposé avant le délai, le délai expiré le repropose.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from melos import availability


def _age_the_verdict(app, days: int) -> None:
    """Recule `checked_at` comme si le constat avait été posé il y a `days` jours."""
    stamp = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with app.db() as conn:
        conn.execute("UPDATE unavailable_tracks SET checked_at = ?", (stamp,))
        conn.commit()


def test_a_title_found_nowhere_is_not_proposed_again(app):
    with app.db() as conn:
        availability.remember(conn, "Autre temps", "PNL", 200)

    with app.db() as conn:
        assert availability.known(conn, "Autre temps", "PNL") is False
        # Le constat porte sur le couple titre/artiste : un homonyme chez un autre artiste reste
        # proposable, sans quoi une recherche malchanceuse griserait un morceau qui existe ailleurs.
        assert availability.known(conn, "Autre temps", "SCH") is None


def test_the_verdict_still_holds_just_before_the_delay(app):
    with app.db() as conn:
        availability.remember(conn, "Autre temps", "PNL", 200)
    _age_the_verdict(app, availability.TTL_DAYS - 1)

    with app.db() as conn:
        assert availability.known(conn, "Autre temps", "PNL") is False


def test_the_title_is_proposed_again_once_the_delay_has_passed(app):
    with app.db() as conn:
        availability.remember(conn, "Autre temps", "PNL", 200)
    _age_the_verdict(app, availability.TTL_DAYS + 1)

    with app.db() as conn:
        assert availability.known(conn, "Autre temps", "PNL") is None


def test_a_new_verdict_sweeps_the_expired_ones(app):
    with app.db() as conn:
        availability.remember(conn, "Vieille absence", "X", None)
    _age_the_verdict(app, availability.TTL_DAYS + 1)

    with app.db() as conn:
        availability.remember(conn, "Nouvelle absence", "Y", None)
        rows = conn.execute("SELECT title_key FROM unavailable_tracks").fetchall()

    assert [row["title_key"] for row in rows] == ["nouvelle absence"]


def test_the_cutoff_has_the_same_shape_as_a_stored_verdict():
    """Le seuil et les constats se comparent en texte : même forme (« …Z »), sinon l’ordre ment."""
    from melos.availability import _cutoff
    from melos.db import now_iso
    assert _cutoff().endswith("Z") and now_iso().endswith("Z"), (_cutoff(), now_iso())
    assert _cutoff() < now_iso()
