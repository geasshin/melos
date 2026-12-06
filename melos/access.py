"""Qui a le droit de parler au serveur.

Melos n'a pas de mot de passe : un appareil qui atteint le port peut tout faire, y compris
supprimer des fichiers gérés. Le serveur écoute sur toutes les interfaces, donc sur un Wi-Fi
public un voisin peut ouvrir la bibliothèque. Cette barrière n'accepte que :

- la boucle locale (le Mac lui-même, l'app macOS, et `tailscale serve` qui relaie depuis 127.0.0.1) ;
- le réseau Tailscale (`100.64.0.0/10` en IPv4, `fd7a:115c:a1e0::/48` en IPv6) ;
- les adresses privées du Wi-Fi local, uniquement si le réglage `lan_access` vaut "1".

Fermé par défaut : le Wi-Fi local est refusé, l'iPhone passe par Tailscale, chez soi comme dehors.
Tout le reste reçoit un 403 lisible, avant le routage.
"""
from __future__ import annotations

import ipaddress

from . import db

SETTING = "lan_access"

LOOPBACK = frozenset({
    ipaddress.ip_address("127.0.0.1"),
    ipaddress.ip_address("::1"),
})

TAILNET = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
)

LOCAL_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)

MESSAGE = ("Ce serveur n’accepte que le Mac et le réseau Tailscale. "
           "Ouvre Tailscale sur cet appareil, ou autorise le Wi-Fi local dans les réglages de Melos.")


def lan_access(app) -> bool:
    """Vrai quand l'utilisateur a explicitement ouvert l'accès au Wi-Fi local."""
    with app.db() as conn:
        return str(db.get_setting(conn, SETTING, "0")) == "1"


def parse(address: str):
    try:
        return ipaddress.ip_address(str(address or "").split("%", 1)[0])
    except ValueError:
        return None


def client_allowed(app, address: str) -> bool:
    ip = parse(address)
    if ip is None:
        return False
    if ip in LOOPBACK or ip.is_loopback:
        return True
    if any(ip in network for network in TAILNET):
        return True
    if lan_access(app) and any(ip in network for network in LOCAL_NETWORKS):
        return True
    return False
