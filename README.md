# Melos

La musique d’Aurélien, servie par son Mac. On cherche un titre, le Mac le télécharge en AAC depuis YouTube Music, le range dans la bibliothèque et le joue aussitôt, sur le Mac comme sur l’iPhone. Aucun compte, aucun abonnement, aucune publicité, rien dans le cloud.

La feuille de route et les corrections en cours vivent dans [`docs/ROADMAP.md`](docs/ROADMAP.md) ; l’état réel du projet, avec ses preuves, dans [`docs/ETAT.md`](docs/ETAT.md).

## Installer

1. Télécharger `Melos-X.Y.Z.dmg` sur la page des releases : https://github.com/geasshin/melos/releases/latest
2. Ouvrir le DMG, glisser Melos dans Applications.
3. Premier lancement : clic droit sur Melos › **Ouvrir** (l’app n’est pas notarisée par Apple, macOS demande une confirmation une fois).

Melos embarque son propre Python : rien d’autre à installer. Fermer la fenêtre ne coupe pas la musique de l’iPhone ; seul Quitter (⌘Q) arrête le serveur.

## Mettre à jour

Dans l’app : Réglages › Version › **Vérifier les mises à jour**, puis **Installer et relancer Melos**. L’app télécharge la nouvelle version depuis GitHub, vérifie sa somme SHA-256, remplace son bundle et se relance. En cas d’échec, l’ancienne version est restaurée.

Après une mise à jour du code par toi-même : `git pull`, `bash desktop/build.sh`, puis remplacer l’app dans Applications.

## Construire depuis le code

```bash
git clone https://github.com/geasshin/melos.git && cd melos
bash desktop/build.sh      # Melos.app, DMG, zip et SHA256SUMS dans dist/
```

La construction demande `uv` et un Python 3.13 géré par uv ; l’app produite n’exige rien.

### En ligne de commande

```bash
./run.sh
```

Le premier lancement prépare l’environnement Python (uv, ou Python 3.11 et plus). Ensuite, ouvrir http://127.0.0.1:8642 dans le navigateur. Si `./run.sh` tourne déjà, l’application macOS s’y connecte au lieu de lancer un second serveur.

## Sur l’iPhone

Sur le même Wi-Fi que le Mac : dans Melos, Réglages › « Sur l’iPhone » affiche l’adresse (du type `http://192.168.1.12:8642`) et un code QR. L’ouvrir dans Safari, puis Partager › Sur l’écran d’accueil. Melos s’ouvre alors en plein écran depuis son icône, et la musique continue écran verrouillé, avec les commandes de l’écran de verrouillage.

Hors de chez soi : installer Tailscale sur le Mac et sur l’iPhone, avec le même compte. L’adresse Tailscale du Mac apparaît alors dans les mêmes réglages ; l’installer sur l’écran d’accueil de la même façon. Tout est détaillé dans `docs/TAILSCALE.md`.

Melos n’a pas de mot de passe et n’accepte que le Mac et les appareils Tailscale : l’accès par le Wi-Fi local est fermé par défaut (Réglages › Sécurité). Sur un Wi-Fi public, personne d’autre ne peut ouvrir la bibliothèque.

Le Mac doit rester allumé et éveillé. Sur secteur, il ne se met pas en veille ; capot fermé, il dort, et Melos se tait.

## Utiliser Melos

- **Chercher** : la bibliothèque répond dès la première lettre, puis le catalogue YouTube Music. Un appui sur un résultat le télécharge et le joue. Les versions live, reprises, remix et accélérées sont écartées du meilleur résultat ; quand deux versions se valent, Melos le dit.
- **Bibliothèque** : titres, albums, artistes, playlists, triés au choix. Le dossier en haut à droite importe un dossier de musique du Mac, sans déplacer ni modifier les fichiers.
- **Lecteur** : un appui joue ; le lecteur plein écran donne la file d’attente, l’aléatoire, la répétition, le volume (sur Mac) et la progression. Melos reprend là où la lecture s’est arrêtée.
- **Playlists** : créer, renommer, ajouter depuis le menu ⋯ de n’importe quel titre, retirer, réordonner.
- **Mix du jour** : au moins trois mix renouvelés chaque matin, tirés de tes artistes les plus écoutés, des ajouts récents et des likes.
- **Artistes et albums** : chaque page lit l’album entier ou les titres populaires ; la discographie complète (Deezer) permet de télécharger un album manquant.
- **Aimer un artiste** : il entre dans la bibliothèque, même sans titre, et ses sorties arrivent dans la playlist Radar, déjà téléchargées. Un titre du radar sans like est supprimé au bout de trente jours (réglable).
- **Likes** : le cœur garde un titre. Retirer un like propose de supprimer le fichier.
- **Importer de Spotify** : coller le lien d’une playlist publique (100 premiers titres), ou déposer un export CSV (Exportify, TuneMyMusic, Soundiiz) pour une playlist entière. Chaque titre passe par la même recherche YouTube Music et arrive dans une playlist du même nom.
- **Réglages** : dossier musique, espace utilisé, mise à jour de yt-dlp, durée du radar, identifiants Spotify facultatifs, adresses pour l’iPhone.

## Où sont les fichiers

| Quoi | Où |
|---|---|
| Base (bibliothèque, playlists, écoutes) | `~/Library/Application Support/Melos/melos.db` |
| Pochettes, caches, journaux | `~/Library/Application Support/Melos/` |
| Titres téléchargés | `~/Music/Melos/<Artiste>/<Album>/` (changeable dans les réglages) |
| Journal de l’application macOS | `~/Library/Logs/Melos/server.log` |

Sauvegarder Melos, c’est copier ces deux dossiers. Un fichier importé reste où il était : Melos ne le supprime jamais.

## Quand ça coince

- **Un téléchargement échoue** : Réglages › Mettre à jour yt-dlp, puis « Relancer Melos ». YouTube change souvent, yt-dlp suit avec quelques jours de retard ; Melos vérifie aussi chaque semaine tout seul.
- **L’iPhone ne joint pas le Mac** : même Wi-Fi (ou Tailscale actif des deux côtés), Mac éveillé. Si macOS demande d’accepter les connexions entrantes pour Melos, accepter.
- **La musique s’arrête écran verrouillé** : vérifier que Melos est ouvert depuis son icône d’écran d’accueil, pas depuis un onglet Safari.

## Développement

```bash
.venv/bin/python -m pytest          # 199 tests, sans réseau
.venv/bin/python -m melos --port 8766 --data-dir <dossier jetable>   # serveur de QA isolé
.venv/bin/python scripts/qa_library.py <dossier>                     # bibliothèque de démonstration fictive
```

Publier une version : `./scripts/release.sh 0.2.0` (voir `docs/RELEASE.md`). Le fonctionnement interne, les conventions et la QA sont dans `AGENTS.md` ; la direction artistique dans `DESIGN.md` ; l’état réel dans `docs/ETAT.md`.
