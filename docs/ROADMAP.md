# Roadmap Melos

Ce document dit ce qui reste à faire, dans quel ordre, et à quoi on reconnaîtra que c’est fait. Il
n’est pas un cahier des charges figé : chaque jalon se discute, mais une fois tranché il s’écrit ici
avec sa preuve, pour qu’une session future ne le défasse pas.

**Comment lire.** Chaque entrée porte une size : **S** (une séance), **M** (deux à trois séances),
**L** (un chantier). Une entrée n’est cochée que lorsqu’elle a sa preuve : un test, une mesure ou une
capture.

**Règle de livraison.** `main` reçoit les commits au fil de l’eau. Une release ne se publie que sur
demande d’Aurélien, jamais automatiquement. Un jalon terminé attend donc sagement dans `main`.

**État de départ, 6 décembre 2026.** 0.1.2 publiée (serveur permanent, ouverture à la connexion,
confirmation avant ⌘Q). `main` va plus loin que la release : correctif d’icône iOS, serveur permanent
launchd, surveillance de version du bundle. 237 tests.

---

## 1. Corrections constatées

Ces défauts ont été vus à l’usage, pas devinés. Chacun dit sa cause avant son correctif.

### 1.1 Le bon enregistrement n’est pas proposé parmi les trois candidats — M

**Mesuré, pas supposé.** Un banc de mesure existe : `scripts/qa_search_bench.py`, avec
`scripts/qa_search_tracks.json` (vingt-sept morceaux réels, dont du rap français difficile). Il fait
exactement ce que fait l’application, puis juge le premier candidat sur le titre, l’artiste et la
durée à trois secondes près.

| Résultat du 6 décembre | Nombre |
|---|---|
| Premier candidat juste | 21 |
| Version différente, correctement signalée (radio edit) | 2 |
| Faux | 4 |
| Erreurs réseau | 0 |

Les quatre échecs sont tous du rap français : PNL « Au DD », Jul « La bandite », Laylow « Mauvais
djo », Tiakola « Mele ». Trois causes distinctes, chacune vérifiée à la main :

- **Le filtre `songs` de YouTube Music cache des morceaux entiers.** « PNL Au DD » avec
  `filter="songs"` ne rend pas « Au DD » : il rend les tubes de PNL (« Simba », « Lion »). Sans
  filtre, « Au DD » sort **en premier**. Pour Jul, le morceau n’existe que comme vidéo officielle
  (chaîne du label), donc jamais dans « songs ».
- **Les titres courts sont mal analysés par les deux services.** « Au DD » est visiblement lu comme
  du bruit, et Deezer répond pour « Tiakola Mele » un autre morceau, « Mélo Décalé ». La référence
  peut donc être fausse avant même le classement.
- **Les durées des deux sources se contredisent.** Pour « Au DD », Deezer annonce 247 s, YouTube
  Music 291 s, soit quarante-quatre secondes d’écart. Le score punit un écart de vingt-cinq secondes
  de dix-huit points : cette pénalité fait perdre le bon morceau quand la référence est douteuse.

**Correctif.**

1. Chercher **sans le filtre `songs`**, garder les résultats de type morceau et vidéo, et classer
   localement. Le score rejette déjà les reprises, les lives et les remixes par ses marqueurs.
2. **Ne plus faire confiance aveuglément à la durée Deezer** : pénalité plafonnée à six points, et
   pénalité annulée quand les deux sources divergent de plus de trente secondes (référence
   douteuse).
3. **Afficher de quoi choisir** dans les trois propositions : album, année, durée, chaîne. Une
   proposition sans album ni durée n’inspire pas confiance, et l’utilisateur doit pouvoir trancher.
4. **Ajouter « aucun ne correspond »** : relance avec la requête élargie, puis propose la recherche
   manuelle libre, et accepte un lien YouTube Music collé.
5. **Vérifier la référence Deezer** avant de s’en servir : si le titre Deezer ne contient pas le
   titre cherché, ignorer la référence au lieu de classer avec elle.

**Preuve.** Le banc doit passer de 21 à **25 premiers justes sur 27**, zéro faux, les deux radio
edits restant signalés. Le test est relancé à chaque modification de la recherche, et le chiffre est
reporté ici.

**À fournir.** Le morceau exact de la capture, pour l’ajouter au jeu. Ce n’est pas bloquant : la
classe d’échec est déjà reproduite avec quatre cas réels.

### 1.2 L’ordre d’un album n’est pas respecté au téléchargement — S

**Constat.** Un album téléchargé arrive dans le désordre, et la vue album ne respecte pas la
tracklist.

**Cause.** `deezer.album()` rend les morceaux dans l’ordre de l’API, sans tri ; la route
`/api/albums/download` les met en file tels quels. Si `track_position` manque, la vue retombe sur un
tri par titre, donc alphabétique.

**Correctif.** Trier par `(disk_number, track_position)` avant la mise en file, refuser une entrée
sans position quand l’album en fournit, et vérifier que `album_detail` garde ce tri.

**Preuve.** Un album avec introduction et interludes, dont la charge utile Deezer est mélangée
volontairement dans le test : la file et la vue sortent dans l’ordre de la tracklist.

### 1.3 L’import Spotify échoue sans dire pourquoi — S

**Constat.** « Spotify a renvoyé une réponse inattendue » sur
`0yVJPqWDFUbq71AWicfNPM`. Vérifié : la page publique répond **404** et l’endpoint oEmbed aussi, donc
la playlist est privée ou supprimée. Le message ne le dit pas.

**Correctif.** Distinguer les cas : 404 (privée ou supprimée), mur de connexion, playlist vide,
réseau coupé. Pour une playlist privée, deux issues : la rendre publique, ou passer par le CSV. Puis,
en option, un chemin authentifié (identifiants Spotify de l’application, stockés dans les réglages)
qui lit les playlists du compte, privées comprises.

**Preuve.** Trois tests : lien privé, lien public, lien mort. Chacun rend son message propre, et le
lien public importe.

### 1.4 Pas de retour ni d’avance, et pas de raccourci de recherche — S

**Constat.** Les flèches manquent, notamment sur ordinateur ; le retour n’existe que sur certains
écrans et seulement en mobile.

**Correctif.** Une barre de navigation discrète en haut, avec précédent, suivant et une loupe qui
ouvre la recherche. Le routeur est déjà un routeur d’historique : il suffit d’exposer
`history.back()` et `history.forward()` avec un état désactivé quand il n’y a rien à faire. Les
écrans gardent leur bouton retour actuel.

**Preuve.** Trois allers-retours accueil → album → morceau → artiste, avec retour puis avance, et
l’état de lecture conservé. Capture iPhone et Mac.

### 1.5 Ce qui casse sans le dire — S

Un téléchargement qui échoue laisse une ligne muette ; un disque plein n’a pas de message dédié ; une
pochette absente n’a pas de repli visuel. Chaque cas reçoit son message en français, prêt à afficher.

---

## 2. Performances et coût d’un serveur permanent

Le serveur tourne désormais en permanence : il doit coûter presque rien quand il ne fait rien.

**Mesuré le 6 décembre, serveur au repos depuis onze minutes** (app macOS en 0.1.1) :

| Mesure | Valeur |
|---|---|
| Mémoire résidente | 61 Mo |
| CPU au repos | 0,0 à 0,3 % |
| Fils | 6 |
| Connexions établies | 2 (la fenêtre ouverte) |
| Données sur disque | 245 Mo |

C’est un bon départ. Le budget à tenir :

| Budget | Cible | Pourquoi |
|---|---|---|
| Mémoire au repos | ≤ 80 Mo | un serveur qui dort ne doit pas peser |
| CPU moyen sur une heure | < 0,5 % | pas de réveil inutile |
| Trafic réseau au repos | 0 octet | rien ne sort sans action |
| Croissance mémoire sur 7 jours | < 5 Mo | pas de fuite lente |
| Démarrage à froid | < 1,5 s | l’app doit s’ouvrir vite |

**Chantiers.**

- **2.1 Audit des réveils — S.** Recenser chaque minuterie et chaque fil : planificateur, file de
  téléchargements, veille de version, SSE du lecteur. Toute boucle à moins de 30 s doit se justifier,
  sinon elle s’allonge ou devient événementielle.
- **2.2 SQLite sous contrôle — S.** `wal_autocheckpoint`, taille maximale du WAL, `PRAGMA
  quick_check` au démarrage, purge des `plays` au-delà de deux ans, index vérifiés par `EXPLAIN
  QUERY PLAN` sur les cinq requêtes les plus fréquentes.
- **2.3 Caches bornés — S.** Pochettes et images distantes : plafond de taille et éviction LRU, sinon
  les 245 Mo deviennent 2 Go en un an.
- **2.4 Journaux tournants — S.** Rotation à 5 Mo avec trois fichiers, pour que le journal d’un
  serveur permanent ne grossisse pas sans fin.
- **2.5 Test de soak 72 h — M.** Un script échantillonne mémoire, CPU, fils, taille du WAL et
  connexions toutes les cinq minutes, et rend un rapport. C’est la preuve du budget, pas une
  intuition.
- **2.6 Coût des imports lourds — S.** `ytmusicapi`, `yt_dlp` et `mutagen` pèsent lourd au démarrage ;
  mesurer et charger à la demande si le gain dépasse 200 ms.

---

## 3. Ce que les plateformes font et qu’on peut reprendre

Recherche en cours sur Spotify, Apple Music et Deezer. La règle : rien de payant, rien qui dépende
d’une API fermée, et une source officielle par ligne.

| Fonctionnalité | Plateforme | Faisable ici | Effort |
|---|---|---|---|
| Récapitulatif annuel (type Wrapped) | Spotify | oui, la table `plays` existe déjà | M |
| Mix personnalisés renouvelés | Spotify, Apple | oui, les mix quotidiens existent | S |
| Paroles synchronisées | Spotify, Apple, Deezer | à confirmer par la recherche | M |
| File d’attente éditable, glisser-déposer | toutes | partiellement fait | S |
| Enchaînement sans blanc (gapless) | Apple, Spotify | oui, un seul élément audio | M |
| Fondu enchaîné (crossfade) | Spotify, Apple | oui, mais deux éléments audio à gérer | L |
| Normalisation de volume | Spotify, Apple | oui, calcul local à l’import | M |
| Égaliseur | Spotify, Deezer | oui, Web Audio, mais écran verrouillé impossible | L |
| Minuteur de sommeil | Spotify, Deezer | oui, côté serveur | S |
| Paroles, crédits, biographies | Deezer, Apple | biographies par Deezer, crédits à vérifier | S |
| Radio d’un morceau ou d’un artiste | Spotify, Deezer | oui, avec Deezer et YouTube Music | M |
| Historique et statistiques d’écoute | Spotify, Apple | oui, `plays` le permet déjà | S |
| Listes collaboratives | Spotify | non, un seul utilisateur | hors périmètre |
| Diffusion sur enceinte (AirPlay, Chromecast) | Apple, Spotify | AirPlay possible depuis iOS, Chromecast non | L |

Le tableau sera complété et corrigé dès le retour de la recherche, avec les sources.

---

## 4. Sources de données gratuites

Même règle : gratuit, documenté, utilisable pour un usage personnel. La recherche vérifie les
conditions (clé obligatoire, quota, attribution). Pistes à confirmer : paroles non synchronisées et
synchronisées, métadonnées ouvertes, identification audio, pochettes et fanart, historique d’écoute
public, recommandations.

---

## 5. Vers la 1.0

La 1.0 n’est pas une liste de fonctionnalités, c’est le moment où l’application ne surprend plus.

### Robustesse

- **5.1 Reprise après coupure — S.** Le Mac dort, le Wi-Fi tombe, le téléphone change de réseau :
  l’interface dit ce qui se passe et reprend seule, sans rechargement manuel.
- **5.2 Téléchargements interrompus — S.** Un fichier partiel est repris ou supprimé, jamais laissé
  dans la bibliothèque.
- **5.3 Disque plein et fichiers corrompus — S.** Message clair, refus propre, aucune écriture
  partielle.
- **5.4 Migration de schéma versionnée — M.** `PRAGMA user_version` et migrations ordonnées, pour
  qu’une mise à jour ne casse jamais une bibliothèque existante.

### Bibliothèque

- **5.5 Recherche locale en plein texte — S.** FTS5 sur titres, artistes et albums, insensible aux
  accents.
- **5.6 Doublons et fusion d’artistes — M.** Le même artiste écrit de deux façons crée deux pages ;
  proposer la fusion, avec aperçu avant application.
- **5.7 Métadonnées éditables — M.** Titre, artiste, album, année, numéro de piste, pochette, pour
  rattraper un mauvais import sans toucher aux fichiers.
- **5.8 Import par glisser-déposer — S.** Un dossier sur la fenêtre, et l’import se lance.

### Écoute

- **5.9 Reprise et continuité — S.** Reprendre exactement où on s’est arrêté, y compris après une
  coupure, et retrouver le bon morceau au déverrouillage.
- **5.10 File d’attente éditable — S.** Réordonner, retirer, insérer ensuite, avec l’état conservé
  après rechargement.

### Application macOS

- **5.11 Menu complet et raccourcis — S.** Lecture, pause, suivant, précédent, volume, recherche.
- **5.12 Notifications de fin de téléchargement — S.** Une notification système discrète.
- **5.13 Mise à jour silencieuse contrôlée — S.** Contrôle quotidien, installation sur clic, jamais
  sans accord.

### PWA iPhone

- **5.14 Coque hors ligne irréprochable — S.** Le Mac dort : l’application s’ouvre, dit pourquoi elle
  ne peut pas jouer, et se rétablit seule au retour du serveur.
- **5.15 Écran verrouillé — S.** Vérifier les commandes, la pochette, la progression, et la reprise
  après appel entrant.

### Qualité

- **5.16 Accessibilité — M.** Contrastes mesurés, focus visible, zones tactiles de 44 px, libellés
  pour lecteur d’écran sur les commandes du lecteur.
- **5.17 QA visuelle automatisée — S.** Les captures des treize routes passent un contrôle de
  débordement et d’erreur JavaScript à chaque modification d’interface, avec comparaison à une
  référence.
- **5.18 Couverture des routes — M.** Un test par route et par code d’erreur, et une mutation qui
  tombe quand on retire un contrôle.
- **5.19 Sauvegarde et restauration — S.** Export de la base et des réglages, restauration guidée,
  vérification d’intégrité avant.

---

## 6. Ordre proposé

1. **Lot A, corrections** : 1.1 à 1.4. C’est ce qui se voit à l’usage, donc d’abord.
2. **Lot B, performances** : 2.1 à 2.4, puis le soak 2.5 comme preuve.
3. **Lot C, récapitulatif annuel** : la fonctionnalité la plus attendue, et la moins risquée.
4. **Lot D, paroles et crédits** : dépend du choix de source.
5. **Lot E, 1.0** : robustesse, bibliothèque, accessibilité, couverture.

---

## 7. Hors périmètre, assumé

Comptes et synchronisation entre appareils, écoute sans le Mac, contenu sous DRM, listes
collaboratives, réseau social. Ces choix découlent du cadrage : tout chez soi, sans cloud, sans
abonnement.

---

## 8. Décisions à prendre

- **Paroles** : quelle source, sachant qu’une source gratuite peut fermer. Faut-il un repli local ?
- **Spotify authentifié** : garder l’import par page publique et CSV, ou ajouter des identifiants
  d’application pour lire aussi les playlists privées ?
- **Récapitulatif annuel** : local seulement, ou partageable en image depuis l’application ?
- **Fondu enchaîné** : vaut-il le coût, sachant qu’il complique l’écran verrouillé et la reprise ?
