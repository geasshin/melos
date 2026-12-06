# Product

<!-- impeccable:product-schema 1 -->

Source : `PROMPT.md` et `docs/00-cadrage.md`, écrits par Aurélien. Rien ici n’est inventé ; ce qui n’y figure pas est marqué comme ouvert.

## Platform

web

## Stack

Délégué à l’agent par le brief (« le design, le front-end, l’architecture… sont ton travail »). Choix : serveur Python 3.13 de la bibliothèque standard, SQLite, interface en fichiers statiques (Preact + htm vendorisés, sans étape de build), coque macOS AppKit/WKWebView autour du même serveur.

## Users

Un seul utilisateur : Aurélien. Il écoute surtout sur son iPhone, PWA installée en plein écran, chez lui en Wi-Fi ou dehors par Tailscale, souvent écran verrouillé. Sur le Mac, il gère la bibliothèque dans la fenêtre de l’app : imports, recherche, playlists, réglages.

## Product Purpose

Un Spotify à usage unique : la musique d’Aurélien, pas le catalogue du monde. On cherche un titre, le Mac le télécharge en AAC et le garde, il joue aussitôt. Réussite : chercher, appuyer, écouter, sans import manuel, avec des mix quotidiens et les nouveautés des artistes suivis qui arrivent seules.

## Positioning

La bibliothèque est des fichiers sur son disque, servis par son Mac. Rien n’est loué, rien ne disparaît quand un catalogue change, aucun compte, aucun abonnement, aucune publicité.

## Operating Context

- iPhone : lecture en marche, écran verrouillé, commandes de l’écran de verrouillage, une main, réseau parfois lent (4G via Tailscale).
- Mac : fenêtre de bureau, souris, tâches de gestion plus longues (import d’un dossier, import d’une playlist Spotify, réglages).
- Le Mac doit être allumé : quand il dort, l’app est muette, et c’est accepté.

## Capabilities and Constraints

- Les douze points de `PROMPT.md` : bibliothèque, recherche YouTube Music et téléchargement, lecteur, playlists, mix quotidiens, pages artiste et album, suivi d’artiste et radar, likes, PWA, réglages, import Spotify, app macOS.
- iOS ne lit pas l’Opus : fichiers m4a/AAC. Téléchargement depuis l’adresse domestique seulement. Stockage hors ligne d’une PWA plafonné.
- Ergonomie inspirée de Spotify pour la densité et la vitesse : un appui pour jouer, recherche immédiate. Ses couleurs ne sont pas reprises.

## Brand Commitments

- Nom : Melos (le chant, en grec). Figé.
- Direction : « minimaliste et un peu futuriste, comme l’app Sylloge, avec davantage de couleur ». Sylloge est monochrome, froide, sobre.
- Aucun abonnement, aucune publicité, aucune monétisation.
- Aurélien rejette le design générique, les titres métaphoriques et les tournures « X, pas Y ».

## Evidence on Hand

Aucune musique réelle n’est fournie : la bibliothèque est livrée vide. Les captures et maquettes utilisent des données de démonstration marquées comme telles.

## Product Principles

1. Un appui suffit pour jouer, partout.
2. La musique de l’utilisateur passe avant l’interface : les pochettes portent la couleur.
3. Ce que fait le Mac se voit : téléchargement, file, erreurs, en clair et en français.
4. Rien ne se perd : un fichier importé n’est jamais touché, une suppression se confirme.
