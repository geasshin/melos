"""Notices : messages que le serveur doit une fois, et leur acquittement par le client."""
from __future__ import annotations

from melos import notices


def test_push_list_and_ack_are_idempotent(app):
    with app.db() as conn:
        notices.push(conn, "migration", "Un message.")
        notices.push(conn, "migration", "Un message.")
        assert notices.list_notices(conn) == [{"id": "migration", "message": "Un message."}]
        notices.ack(conn, "migration")
        notices.ack(conn, "migration")
        assert notices.list_notices(conn) == []


def test_push_keeps_the_order_and_replaces_a_message(app):
    with app.db() as conn:
        notices.push(conn, "a", "Premier.")
        notices.push(conn, "b", "Deuxième.")
        notices.push(conn, "a", "Premier, corrigé.")
        assert notices.list_notices(conn) == [
            {"id": "a", "message": "Premier, corrigé."},
            {"id": "b", "message": "Deuxième."},
        ]


def test_ack_of_an_unknown_id_is_fine(app):
    with app.db() as conn:
        notices.push(conn, "garde", "Reste là.")
        notices.ack(conn, "inconnu")
        assert notices.list_notices(conn) == [{"id": "garde", "message": "Reste là."}]


def test_the_stored_setting_ignores_broken_entries(app):
    from melos import db
    with app.db() as conn:
        db.set_setting(conn, notices.SETTING, ["pas un objet", {"id": 3}, {"id": "ok", "message": "Lu."}])
        assert notices.list_notices(conn) == [{"id": "ok", "message": "Lu."}]


# ---------------------------------------------------------------- the routes

def test_get_notices_then_delete_each_one(app, client):
    with app.db() as conn:
        notices.push(conn, "bonjour", "Bonjour.")
        notices.push(conn, "autre", "Autre.")

    status, body = client.get("/api/notices")
    assert status == 200
    assert body == {"notices": [{"id": "bonjour", "message": "Bonjour."},
                                {"id": "autre", "message": "Autre."}]}

    assert client.delete("/api/notices/bonjour") == (200, {"ok": True})
    assert client.get("/api/notices")[1] == {"notices": [{"id": "autre", "message": "Autre."}]}

    # Idempotent : acquitter deux fois, ou un id jamais vu, répond ok sans toucher au reste.
    assert client.delete("/api/notices/bonjour") == (200, {"ok": True})
    assert client.delete("/api/notices/jamais-vu") == (200, {"ok": True})
    assert client.get("/api/notices")[1] == {"notices": [{"id": "autre", "message": "Autre."}]}


def test_an_id_encoded_by_the_client_is_acknowledged(app, client):
    """Le client encode l’identifiant (encodeURIComponent) : « : » arrive « %3A ».

    Sans décodage, la route répondait ok sans rien retirer, et la notice d’un import interrompu
    (job_interrupted:import) serait revenue à chaque ouverture de l’application.
    """
    with app.db() as conn:
        notices.push(conn, "job_interrupted:import", "L’import a été interrompu.")
        notices.push(conn, "autre", "Autre.")

    assert client.delete("/api/notices/job_interrupted%3Aimport") == (200, {"ok": True})

    assert client.get("/api/notices")[1] == {"notices": [{"id": "autre", "message": "Autre."}]}
