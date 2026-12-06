"""Barrière réseau : qui peut parler au serveur, et ce que le refus raconte."""
from __future__ import annotations

import pytest

from melos import access


def test_loopback_always_allowed(app):
    assert access.client_allowed(app, "127.0.0.1")
    assert access.client_allowed(app, "::1")


def test_tailnet_always_allowed(app):
    for address in ("100.64.0.1", "100.104.246.42", "100.127.255.254", "fd7a:115c:a1e0::9533:f62e"):
        assert access.client_allowed(app, address), address


def test_lan_closed_by_default(app):
    for address in ("192.168.1.12", "10.0.0.5", "172.16.4.4"):
        assert not access.client_allowed(app, address), address


def test_lan_opens_with_the_setting(app):
    from melos import db
    with app.db() as conn:
        db.set_setting(conn, access.SETTING, "1")
    assert access.client_allowed(app, "192.168.1.12")
    with app.db() as conn:
        db.set_setting(conn, access.SETTING, "0")
    assert not access.client_allowed(app, "192.168.1.12")


def test_public_addresses_are_refused_even_with_lan_open(app):
    from melos import db
    with app.db() as conn:
        db.set_setting(conn, access.SETTING, "1")
    for address in ("8.8.8.8", "203.0.113.9", "2001:db8::1"):
        assert not access.client_allowed(app, address), address


def test_garbage_is_refused(app):
    for address in ("", "nonsense", None, "127.0.0.1.example.com"):
        assert not access.client_allowed(app, address), address
    # une IPv6 avec identifiant de zone reste lisible
    assert access.client_allowed(app, "fe80::1%en0") is False


def test_request_from_a_stranger_is_refused(client, monkeypatch):
    monkeypatch.setattr(access, "client_allowed", lambda app, address: False)
    status, body = client.get("/api/tracks")
    assert status == 403
    assert body["error"]["code"] == "network_denied"
    assert "Tailscale" in body["error"]["message"]


def test_allowed_request_passes(client):
    status, body = client.get("/api/tracks")
    assert status == 200


def test_settings_expose_and_toggle_lan_access(client):
    status, settings = client.get("/api/settings")
    assert status == 200 and settings["lan_access"] is False
    urls = [a["label"] for a in settings["addresses"]]
    assert "Ce Mac" in urls
    status, settings = client.patch("/api/settings", {"lan_access": True})
    assert status == 200 and settings["lan_access"] is True
    status, settings = client.patch("/api/settings", {"lan_access": False})
    assert status == 200 and settings["lan_access"] is False
