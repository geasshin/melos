# Roadmap Melos

**Par où commencer, 7 décembre 2026.** Ce document a deux âges. Les sections **1 à 8** sont le plan
d’origine (6 décembre) : elles disent pourquoi les choses sont faites comme elles sont, et plusieurs de
leurs entrées sont **terminées**. Les sections **9 à 15** sont l’état à jour : §9 les chantiers qui
restent, §10 le carnet de corrections, §11 la performance, §12 la revérification, §13 le hors ligne sur
l’iPhone, §14 l’import, §15 les décisions. **Une session qui implémente commence par §15, puis §9 et §10.** Elle ne relit pas §1 à §8
comme une liste de tâches.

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

### 1.1 Le bon enregistrement n’est pas proposé parmi les trois candidats (livré)

**Livré le 6 décembre, mesure à l’appui : banc de 27 morceaux → 25 premiers justes, 2 radio edits,
0 faux, 27 acceptables.** Deux entrées du banc étaient fausses et ont été corrigées : « Mauvais djo »
est un artiste, pas un morceau de Laylow (c’est un titre de Ninho), et aucun morceau « Mele »
n’existe chez Tiakola (c’est « Mélo Décalé »). Ce qui a changé : recherche sans le filtre `songs`,
fusion des rayons qui portent une durée, version d’album préférée au clip, pénalité de durée plafonnée
à 6 points et annulée au-delà de 30 s d’écart, référence Deezer ignorée quand son titre ne partage
aucun mot avec la requête. Coût mesuré : environ 1 seconde par recherche, deux à trois appels.


**Ce qui suit est mesuré.** Un banc de mesure existe : `scripts/qa_search_bench.py`, avec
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

### 1.2 L’ordre d’un album n’est pas respecté au téléchargement (livré)

**Livré le 6 décembre.** `deezer.sort_tracks` trie disque puis piste, avec repli déterministe sur le
titre quand les positions manquent ; la file et la vue album partagent la même clé. Éprouvé par une
charge utile mélangée : file et vue sortent dans l’ordre de la tracklist, et neutraliser le tri fait
tomber quatre tests.


**Constat.** Un album téléchargé arrive dans le désordre, et la vue album ne respecte pas la
tracklist.

**Cause.** `deezer.album()` rend les morceaux dans l’ordre de l’API, sans tri ; la route
`/api/albums/download` les met en file tels quels. Si `track_position` manque, la vue retombe sur un
tri par titre, donc alphabétique.

**Correctif.** Trier par `(disk_number, track_position)` avant la mise en file, refuser une entrée
sans position quand l’album en fournit, et vérifier que `album_detail` garde ce tri.

**Preuve.** Un album avec introduction et interludes, dont la charge utile Deezer est mélangée
volontairement dans le test : la file et la vue sortent dans l’ordre de la tracklist.

### 1.3 L’import Spotify échoue sans dire pourquoi (livré)

**Livré le 6 décembre.** Quatre cas distincts, chacun avec son message : playlist privée ou inconnue,
mur de connexion, playlist vide, panne réseau. La page réelle de la playlist privée rend maintenant
« Spotify ne trouve pas cette playlist : elle est privée ou n’existe plus. Rends-la publique, ou
exporte-la en CSV, par exemple avec Exportify. » Le chemin CSV est inchangé.


**Constat.** « Spotify a renvoyé une réponse inattendue » sur
`0yVJPqWDFUbq71AWicfNPM`. Vérifié : la page publique répond **404** et l’endpoint oEmbed aussi, donc
la playlist est privée ou supprimée. Le message ne le dit pas.

**Correctif.** Distinguer les cas : 404 (privée ou supprimée), mur de connexion, playlist vide,
réseau coupé. Pour une playlist privée, deux issues : la rendre publique, ou passer par le CSV. Puis,
en option, un chemin authentifié (identifiants Spotify de l’application, stockés dans les réglages)
qui lit les playlists du compte, privées comprises.

**Preuve.** Trois tests : lien privé, lien public, lien mort. Chacun rend son message propre, et le
lien public importe.

### 1.4 Pas de retour ni d’avance, et pas de raccourci de recherche (livré)

**Livré le 6 décembre.** Barre discrète en haut de chaque écran : précédent, suivant, recherche.
L’historique du routeur est indexé dans `history.state`, donc l’état de l’avance est fiable même
après un lien `#`. Mesuré en WebKit : quatre navigations, retour, avance, retour, les deux boutons
s’activent et se désactivent au bon moment, aucune erreur JavaScript.



**Constat.** Les flèches manquent, notamment sur ordinateur ; le retour n’existe que sur certains
écrans et seulement en mobile.

**Correctif.** Une barre de navigation discrète en haut, avec précédent, suivant et une loupe qui
ouvre la recherche. Le routeur est déjà un routeur d’historique : il suffit d’exposer
`history.back()` et `history.forward()` avec un état désactivé quand il n’y a rien à faire. Les
écrans gardent leur bouton retour actuel.

**Preuve.** Trois allers-retours accueil → album → morceau → artiste, avec retour puis avance, et
l’état de lecture conservé. Capture iPhone et Mac.

### 1.5 Ce qui casse sans le dire (S)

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

- **2.1 Audit des réveils (S).** Recenser chaque minuterie et chaque fil : planificateur, file de
  téléchargements, veille de version, SSE du lecteur. Toute boucle à moins de 30 s doit se justifier,
  sinon elle s’allonge ou devient événementielle.
- **2.2 SQLite sous contrôle (S).** `wal_autocheckpoint`, taille maximale du WAL, `PRAGMA
  quick_check` au démarrage, purge des `plays` au-delà de deux ans, index vérifiés par `EXPLAIN
  QUERY PLAN` sur les cinq requêtes les plus fréquentes.
- **2.3 Caches bornés (S).** Pochettes et images distantes : plafond de taille et éviction LRU, sinon
  les 245 Mo deviennent 2 Go en un an.
- **2.4 Journaux tournants (S).** Rotation à 5 Mo avec trois fichiers, pour que le journal d’un
  serveur permanent ne grossisse pas sans fin.
- **2.5 Test de soak 72 h (M).** Un script échantillonne mémoire, CPU, fils, taille du WAL et
  connexions toutes les cinq minutes, et rend un rapport. C’est la preuve du budget, pas une
  intuition.
- **2.6 Coût des imports lourds (S).** `ytmusicapi`, `yt_dlp` et `mutagen` pèsent lourd au démarrage ;
  mesurer et charger à la demande si le gain dépasse 200 ms.

---

## 3. Ce que les plateformes font et qu’on peut reprendre

Trois listes ramenées par la recherche du 6 décembre (Spotify, Apple Music et Deezer), puis
recoupées. Rien de payant, rien qui dépende d’une API fermée, une source officielle par ligne. Les
doublons entre plateformes sont fusionnés, et le tri est fait par ce que ça change à l’usage.

### 3.1 Écoute

| Fonctionnalité | Ce que ça donne dans Melos | Effort | Source |
|---|---|---|---|
| Radio à partir d’un titre | **retiré** le 6 décembre : le propriétaire n’en veut pas. La file se répète d’elle-même, ce qui couvre le besoin | S | [Spotify Radio](https://support.spotify.com/us/article/spotify-radio) |
| Flow, file infinie | même idée, mais pilotée par les likes et les skips : ce qu’on aime revient, ce qu’on saute disparaît | M | [Deezer Flow](https://www.deezer.com/explore/en-us/features/flow) |
| Mélange intelligent | toutes les trois ou quatre pistes, un titre voisin s’insère, marqué comme proposition et retirable | M | [Smart Shuffle](https://support.spotify.com/us/article/shuffle-play) |
| Enchaînement sans blanc | le titre suivant est préchargé avant la fin du courant : plus de silence entre deux pistes d’un album | M | [Transitions](https://support.spotify.com/us/article/tracks-transitions) |
| Normalisation du volume | un morceau calme et un morceau fort au même niveau ; gain mesuré à l’import, appliqué à la lecture quand ffmpeg est là | M | [Normalisation Spotify](https://support.spotify.com/us/article/volume-normalization) |
| Minuteur de sommeil | arrêt après une durée choisie, sans laisser la musique tourner toute la nuit | S | [Deezer, minuteur](https://support.deezer.com/hc/en-gb/articles/360015502157-Deezer-Sleep-Timer) |
| File persistante et éditable | la file survit à la fermeture, se réordonne, et accepte « ajouter ensuite » | S | [File Spotify](https://support.spotify.com/us/article/play-queue) |

### 3.2 Découverte

| Fonctionnalité | Ce que ça donne dans Melos | Effort | Source |
|---|---|---|---|
| Mix quotidiens | **déjà là** : à généraliser par artiste, par décennie et par humeur | S | [Spotify Mixes](https://support.spotify.com/us/article/spotify-mixes) |
| Découvertes de la semaine | une sélection hebdomadaire de titres jamais écoutés, calculée sur les artistes voisins | M | [Playlists Spotify](https://support.spotify.com/us/article/find-playlists) |
| En boucle | deux listes : les titres les plus écoutés des trente derniers jours, et ceux qu’on écoutait avant | S | [Playlists Spotify](https://support.spotify.com/us/article/find-playlists) |
| Daylist | un mix qui change dans la journée, dont le titre décrit le moment, calculé sur les mêmes heures des semaines passées | M | [Playlists Spotify](https://support.spotify.com/us/article/find-playlists) |
| Radar des sorties | **presque là** : `follows.py` et le radar existent, il reste à y ajouter « dans le genre de » | S | [Suivre un artiste](https://support.spotify.com/us/article/follow-artists-podcasts-and-shows) |
| Quiz musical | dix extraits de dix secondes, quatre propositions, score local. Amusant, sans aucun enjeu de réseau | M | [Deezer, quiz](https://www.deezer.com/explore/en-us/features/music-quiz/) |

### 3.3 Bibliothèque et classement

| Fonctionnalité | Ce que ça donne dans Melos | Effort | Source |
|---|---|---|---|
| Playlists intelligentes | une playlist définie par des règles (genre, année, like, nombre d’écoutes) qui se remplit seule et reste juste | M | [Smart playlists Apple](https://support.apple.com/guide/music/create-edit-and-delete-smart-playlists-mus1712973f4/mac) |
| Recherche par champs | `artiste:`, `album:`, `année:` dans la barre de recherche, combinables | S | [Recherche Spotify](https://support.spotify.com/us/article/search) |
| Recherche par paroles | trois mots suffisent à retrouver un titre ; fonctionne hors ligne sur les paroles déjà en cache | M | [Recherche Spotify](https://support.spotify.com/us/article/search) |
| Dossiers de playlists | rangement imbriqué des playlists, avec fil d’Ariane | S | [Dossiers Spotify](https://support.spotify.com/us/article/playlist-folders) |
| Albums favoris | un cœur sur la page album et une section Albums dans la bibliothèque | S | [Bibliothèque Deezer](https://support.deezer.com/hc/en-gb/articles/115004269049-Library-on-Deezer) |
| Historique d’écoute | **Fait** : `GET /api/history` paginé, et la vue `static/js/views/history.js`, routée (`history: HistoryView` dans `app.js`) | S | [Historique Deezer](https://support.deezer.com/hc/en-gb/articles/115004523129-Access-Your-Deezer-Listening-History) |
| Récapitulatif mensuel et annuel | **première version livrée et arbitrée** (`melos/stats.py`, `static/js/views/recap.js`, `docs/WRAPPED.md`) : huit cartes, partage PNG en prototype, 12 tests. Reste la version mensuelle à exposer, et l’image de partage à redessiner sur un modèle plus fort | M | [Spotify Wrapped](https://support.spotify.com/fr/article/spotify-wrapped) et [récap Deezer](https://www.deezer.com/explore/en-us/features/my-deezer-year-and-music-recap) |
| Session privée | une écoute qui ne compte ni dans les statistiques ni dans les mix, expirée seule au bout de six heures | S | [Session privée](https://support.spotify.com/us/article/private-listening) |

### 3.4 Contenu et appareil

| Fonctionnalité | Ce que ça donne dans Melos | Effort | Source |
|---|---|---|---|
| Paroles synchronisées | **livré** : route `GET /api/tracks/<id>/lyrics`, cache local définitif, cache négatif de sept jours, feuille « Paroles » qui suit la lecture. Mesuré : première récupération 1,6 s, second appel 2,5 ms depuis le cache, 100 lignes sur « One More Time ». | M | [Paroles Spotify](https://support.spotify.com/us/article/lyrics) et [paroles Deezer](https://support.deezer.com/hc/en-gb/articles/115004271149-Play-Share-And-Translate-Lyrics-with-Deezer) |
| Crédits du morceau | auteurs, compositeurs, producteurs, via MusicBrainz et Wikidata ; couverture partielle assumée | M | [Crédits Apple Music](https://support.apple.com/guide/music-web/view-song-credits-apdm3b93fb16/web) |
| Import Deezer | étendre l’import existant à un lien Deezer public, même file de téléchargement | M | [Transfert Deezer](https://www.deezer.com/explore/en-us/features/transfer-playlist/) |
| Mini-lecteur | une fenêtre compacte avec pochette, commandes et file, taille mémorisée | S | [Mini-lecteur Apple](https://support.apple.com/guide/music/use-music-miniplayer-mus71d7dcfce/mac) |

### 3.5 Playlists et mix personnels

**Ajouter un titre à une playlist en deux gestes.** Le menu `⋯` d’un titre contient déjà « Ajouter à
une playlist… », avec la liste des playlists et « Nouvelle playlist ». Le problème était l’accès, pas
la fonction : sur Mac le bouton restait à opacité zéro jusqu’au survol, il n’existait ni sur le
mini-lecteur de l’iPhone ni sur la barre du Mac, et l’appui long n’ouvrait rien sur mobile. Corrigé
le 6 décembre : bouton visible à 45 %, appui long de 450 ms sur un écran tactile, et `⋯` sur les deux
barres de lecture.

Ce qui reste, si l’usage le réclame :

| Facilité | Ce que ça change | Effort |
|---|---|---|
| Ajouter à une playlist depuis la recherche | un titre trouvé sans être téléchargé s’ajoute quand même à la liste d’envies | S |
| Ajout en masse | sélectionner plusieurs titres d’un album ou d’une recherche, puis une seule action | M |

**Mix personnels d’artistes.** Backend livré le 6 décembre (`melos/custom_mixes.py`, quatre routes,
8 tests, schéma en base) ; **l’interface est faite** (C-30 : page `#/mes-mix/<id>`, et la section
« Mes mix et mes playlists » de l’accueil). Une entité distincte des playlists : on choisit des artistes, et
le mix se reconstruit chaque jour avec **les titres likés de ces artistes uniquement**. Il ne
télécharge rien, il ne pioche pas ailleurs, et il change de contenu d’un jour à l’autre sans
intervention.

- **Données** : une table `custom_mixes` (nom, date de création) et `custom_mix_artists`
  (mix, artiste). Aucune duplication de morceaux.
- **Génération** : déterministe par couple (jour, mix), comme les mix quotidiens existants, donc
  **aucune tâche planifiée** n’est nécessaire : le contenu change parce que la graine change.
- **Règle de contenu** : titres likés des artistes choisis, sans répétition dans un même mix. Si le
  total est inférieur à cinq titres, repli sur les titres écoutés des mêmes artistes, en le disant
  dans le sous-titre.
- **Interface** : sur la page Mix, « Nouveau mix » ouvre une feuille avec un nom, une recherche
  d’artistes et une sélection multiple. L’aperçu annonce le nombre de titres disponibles avant
  d’enregistrer. Le mix apparaît avec un badge « personnel », et reste modifiable.
- **Preuve** : créer un mix avec deux artistes de la bibliothèque de QA, vérifier que tous les titres
  sont likés et appartiennent aux artistes choisis ; générer le lendemain et vérifier que la
  sélection change sans que rien d’autre ne bouge.

### 3.6 Refusé, et pourquoi

- **Égaliseur** : sur iPhone, il exige Web Audio, qui ne joue pas écran verrouillé. La seule voie
  serait un égaliseur natif dans la coque macOS, donc pas dans la PWA. Écarté tant que l’écran
  verrouillé reste un invariant.
- **Canvas** (boucle vidéo sur l’écran de lecture) : Spotify ne publie pas ces boucles, Deezer ne les
  expose pas. Faisable seulement si l’utilisateur dépose sa propre vidéo à côté du fichier.
- **Fondu enchaîné** : refusé par Aurélien le 6 décembre. Il obligerait deux éléments audio, donc à
  sortir de l’invariant du lecteur unique, pour un gain d’agrément limité.
- **Blend** et **Jam** : ils supposent plusieurs auditeurs. Melos n’a qu’une bibliothèque et qu’un
  propriétaire. Hors périmètre, comme les listes collaboratives.

---

## 4. Sources de données gratuites

Vérifié le 6 décembre, documentations ouvertes. La contrainte qui compte est dans la colonne
conditions, pas dans la promesse.

| Source | Ce qu’elle fournit | Conditions | Verdict |
|---|---|---|---|
| [LRCLIB](https://lrclib.net/docs) | paroles brutes et synchronisées (LRC), indicateur instrumental, recherche par titre, artiste et durée | aucune clé ; `User-Agent` descriptif obligatoire ; ≈45 req/min anonyme, 90 en s’identifiant, 180 en enregistrant l’application ; CORS ouvert | utilisable |
| [MusicBrainz](https://musicbrainz.org/doc/MusicBrainz_API) | artistes, sorties, dates, relations, genres, ISRC, identifiants stables | sans clé ; `User-Agent` avec contact ; **1 requête/s**, sinon 503 ; cœur des données en CC0 | utilisable, à espacer |
| [Cover Art Archive](https://musicbrainz.org/doc/Cover_Art_Archive/API) | pochettes avant, arrière, intérieures, en 250, 500 et 1200 px | même politesse que MusicBrainz ; droits conservés par les labels | utilisable |
| [AcoustID](https://acoustid.org/webservice) | identification d’un fichier par empreinte audio, pour taguer une bibliothèque existante | clé d’application gratuite ; non commercial ; 3 req/s ; clé utilisateur obligatoire à partir de 2027 | utilisable |
| [ListenBrainz](https://listenbrainz.readthedocs.io/en/latest/users/api/index.html) | historique, statistiques, popularité, recommandations | jeton utilisateur ; 1 appel/s ; `User-Agent` ; HTTPS seulement | utilisable |
| [Last.fm](https://www.last.fm/api) | artistes similaires, tags, biographies, titres populaires | clé gratuite après compte ; attribution ; pas de paroles ni de fichiers | utilisable |
| [TheAudioDB](https://www.theaudiodb.com/free_music_api) | biographies, fanart, logos, pochettes, genres | clé publique « 123 » en gratuit ; API v1 seulement ; 30 req/min | utilisable |
| [Wikidata](https://www.wikidata.org/wiki/Wikidata:Data_access) | biographies, genres, dates, sites officiels, identifiants croisés | sans clé ; `User-Agent` ; CC0, Wikipédia en CC BY-SA avec attribution | utilisable |
| [Discogs](https://www.discogs.com/developers) | crédits, labels, formats, dates, versions | clé et secret, ou jeton ; 60 req/min ; images derrière authentification | utilisable, plus lourd |
| [Deezer](https://developers.deezer.com/termsofuse) | recherche, métadonnées, ISRC, pochettes, extraits | **aucune clé sur les endpoints publics** (vérifié aujourd’hui), mais conditions durcies depuis octobre 2026 et documentation derrière une connexion | utilisable, appoint fragile |
| [Genius](https://docs.genius.com/) | annotations et pages, pas le texte des paroles | OAuth2 ; l’API ne rend pas les paroles, les extraire contredit les conditions | écartée |
| [iTunes Search](https://performance-partners.apple.com/search-api) | métadonnées et pochettes du catalogue Apple | contenu promotionnel seulement, pas de cache, pas d’usage autonome | écartée |
| [Musixmatch](https://developer.musixmatch.com/) | paroles et traductions | clé ; offre gratuite invérifiable sans compte | à vérifier |
| [fanart.tv](https://fanart.tv/api-docs/api-v3/) | fonds, logos, bannières | clé par compte ; page documentée surtout pour films et séries | à vérifier |

Deux conséquences pour la suite. Les paroles viennent de **LRCLIB**, gratuit et sans clé, et restent
un usage privé : une API qui répond ne donne pas le droit de publier des paroles. Et **Deezer reste un
appoint** : l’API publique fonctionne aujourd’hui sans clé, mais ses conditions ont changé et rien ne
garantit qu’elles ne ferment pas. Aucune fonctionnalité ne doit en dépendre seule : MusicBrainz,
TheAudioDB et Wikidata couvrent le repli.

## 5. Vers la 1.0

La 1.0 n’est pas une liste de fonctionnalités, c’est le moment où l’application ne surprend plus.

### Robustesse

- **5.1 Reprise après coupure (S).** Le Mac dort, le Wi-Fi tombe, le téléphone change de réseau :
  l’interface dit ce qui se passe et reprend seule, sans rechargement manuel.
- **5.2 Téléchargements interrompus (S).** Un fichier partiel est repris ou supprimé, jamais laissé
  dans la bibliothèque.
- **5.3 Disque plein et fichiers corrompus (S).** Message clair, refus propre, aucune écriture
  partielle.
- **5.4 Migration de schéma versionnée (M).** `PRAGMA user_version` et migrations ordonnées, pour
  qu’une mise à jour ne casse jamais une bibliothèque existante.

### Bibliothèque

- **5.5 Recherche locale en plein texte (livré).** Index FTS5 sur titres, artistes et albums, insensible aux accents : mesuré à 0,4 ms sur 10 001 morceaux, contre 21,9 ms pour l’ancien filtrage. Recherche des préfixes de mots seulement (pas de sous-chaîne). FTS5 sur titres, artistes et albums, insensible aux
  accents.
- **5.6 Doublons et fusion d’artistes (M).** Le même artiste écrit de deux façons crée deux pages ;
  proposer la fusion, avec aperçu avant application.
- **5.7 Métadonnées éditables (M).** Titre, artiste, album, année, numéro de piste, pochette, pour
  rattraper un mauvais import sans toucher aux fichiers.
- **5.8 Import par glisser-déposer (S).** Un dossier sur la fenêtre, et l’import se lance.

### Écoute

- **5.9 Reprise et continuité (S).** Reprendre exactement où on s’est arrêté, y compris après une
  coupure, et retrouver le bon morceau au déverrouillage.
- **5.10 File d’attente éditable (état conservé livré).** `GET` et `PUT /api/queue` valident et bornent la file ; la reprise existait déjà par `/api/player`. Le réordonnancement à la main reste à faire. Réordonner, retirer, insérer ensuite, avec l’état conservé
  après rechargement.

### Application macOS

- **5.11 Menu complet et raccourcis (S).** Lecture, pause, suivant, précédent, volume, recherche.
- **5.12 Notifications de fin de téléchargement (S).** Une notification système discrète.
- **5.13 Mise à jour silencieuse contrôlée (livré).** Contrôle quotidien à 11 h, jamais d’installation seule, interrupteur dans les réglages ; une panne réseau n’écrit pas de faux succès. Contrôle quotidien, installation sur clic, jamais
  sans accord.

### PWA iPhone

- **5.14 Coque hors ligne irréprochable (S).** Le Mac dort : l’application s’ouvre, dit pourquoi elle
  ne peut pas jouer, et se rétablit seule au retour du serveur.
- **5.15 Écran verrouillé (S).** **Fait** : commandes vérifiées par Aurélien le 7 décembre, reprise
  après un appel entrant confirmée par lui le 16 décembre 2026.

### Qualité

- **5.16 Accessibilité (M).** Contrastes mesurés, focus visible, zones tactiles de 44 px, libellés
  pour lecteur d’écran sur les commandes du lecteur.
- **5.17 QA visuelle automatisée (S).** Les captures des treize routes passent un contrôle de
  débordement et d’erreur JavaScript à chaque modification d’interface, avec comparaison à une
  référence.
- **5.18 Couverture des routes (M).** Un test par route et par code d’erreur, et une mutation qui
  tombe quand on retire un contrôle.
- **5.19 Sauvegarde et restauration (S).** Export de la base et des réglages, restauration guidée,
  vérification d’intégrité avant.

---

## 6. Ordre proposé

1. **Lot A, corrections** : 1.1 à 1.4. C’est ce qui se voit à l’usage, donc d’abord.
2. **Lot A2, gestes du quotidien** : sélection multiple et ajout en masse, playlist à règles. Une
   séance chacun, et c’est ce qui se sent à chaque usage.
3. **Lot B, performances** : 2.1 à 2.4, puis le soak 2.5 comme preuve. Le serveur permanent tourne
   désormais en continu : ce lot n’est pas un luxe.
4. **Lot C, écoute** : radio, file persistante et éditable, enchaînement sans blanc, minuteur. Des
   gestes du quotidien, à faible risque.
5. **Lot D, souvenirs** : le récapitulatif annuel est fait ; restent la vue mensuelle, l’historique
   et « en boucle », qui s’appuient sur les mêmes calculs.
6. **Lot E, découverte et mix personnels** : découvertes de la semaine, daylist, mélange intelligent. À faire une fois
   que les statistiques existent, puisqu’ils s’appuient dessus.
7. **Lot F, contenu** : paroles synchronisées et recherche par paroles via LRCLIB, crédits par
   MusicBrainz. Dépend d’un choix de source, et d’un cache local.
8. **Lot G, bibliothèque** : playlists intelligentes, recherche par champs, dossiers, albums favoris.
9. **Lot H, 1.0** : robustesse, accessibilité, couverture, QA visuelle.

---

## 7. Hors périmètre, assumé

Comptes et synchronisation entre appareils, écoute sans le Mac, contenu sous DRM, listes
collaboratives, réseau social. Ces choix découlent du cadrage : tout chez soi, sans cloud, sans
abonnement.

---

## 8. Décisions

**Tranchées le 6 décembre.**

- **Paroles** : récupération automatique chez LRCLIB, cache local, pas de saisie manuelle. Couverture
  mesurée à 93 % sur vingt-sept morceaux réels, une requête par titre, zéro boucle.
- **Spotify authentifié** : non. Depuis le 11 février 2026, une application en mode développement
  exige que son propriétaire ait Spotify Premium, plafonne à cinq utilisateurs autorisés, et le mode
  quota étendu n’accepte plus que des organisations. Le gain se limite à lire des playlists privées,
  alors que Melos obtient déjà ses métadonnées ailleurs. Pour une playlist privée, le chemin reste
  l’export CSV, fait une fois, à la main.
- **Récapitulatif annuel** : oui, et soigné. Spécification dans `docs/WRAPPED.md`, partage en image
  dès la première version.
- **Fondu enchaîné** : non.
- **Égaliseur** : non sur l’iPhone, Web Audio y casse l’écran verrouillé.

**Ouvertes.**

- **Mix personnels** : uniquement les titres likés, comme demandé, ou complétés par les plus écoutés
  des mêmes artistes quand il y en a moins de cinq ?
- **Régénération des mix** : à minuit local, ou au premier lancement de la journée ?

---

## 9. Ce qui reste

**État au 16 décembre 2026 : la 0.5.0 est publiée**, version qu’Aurélien laisse tourner un moment.
Relevé sur tout le document le même jour : hors décisions, aucun chantier ni correction n’était
ouvert. Le 17 décembre, un défaut relevé à l’usage a rouvert le carnet : **C-54**, le bouton lecture
d’un casque qui lance Apple Music au lieu de Melos (§10). Les tableaux qui suivent (§K, §17, A à H)
gardent l’histoire du 7 au 16 décembre ; ce n’est pas une liste de tâches.

Ce qui reste, et rien ne presse :

- **D12, le récap annuel façon Wrapped** : pas lancé, sur décision d’Aurélien du 16 décembre. Rien à
  faire tant qu’il ne le redemande pas.
- **P6, la consommation pendant une lecture (§11)** : facultatif, demande le mot de passe
  administrateur pour `powermetrics`.
- **C-54, le bouton lecture d’un casque après une pause sur l’iPhone (§10)** : à essayer sur
  l’appareil d’Aurélien, taille S. Ça peut se solder par une limite d’iOS inscrite dans `docs/ETAT.md`
  plutôt que par une correction.

Fait le 16 décembre, preuves dans `docs/ETAT.md` (une section chacun) : C-49 (un album garde tous ses
artistes), C-50 (un titre d’invité ne coupe plus un disque en deux) et C-51 (le mix quotidien puise dans
toute la bibliothèque), publiés en 0.4.27 ; C-52 et C-53 (refus de la plateforme) et la tenue dans la
durée (ménage quotidien des caches), publiés en 0.5.0. Toutes les vérifications sur l’appareil sont
faites, confirmées par Aurélien.

**Où chercher les prochains défauts**, puisque la feuille de route est vide : le journal du vrai
serveur (`~/Library/Application Support/Melos/logs/melos.log`, à grouper par type d’erreur) et la
taille des dossiers de données. C’est ainsi qu’ont été trouvés C-52 et les 2,3 Go de caches.

### K. Ce que l’essai du 10 décembre au soir sur l’iPhone a relevé

Aurélien a utilisé l’app dehors, en avion, sur son téléphone. Ce qui marche : **le hors ligne est
confirmé sur l’appareil** (mode avion, un album gardé écouté en entier), **la place accordée se lit**
dans Réglages › Sur cet iPhone (un album téléchargé, 50 Mo, effacé derrière), et **le glisser marche**
sur une carte d’album, de titre, de mix du jour, de nouveautés et de playlist.

Ordre de priorité arrêté avec lui. P1 empêche de dire « utilisable à 100 % » ; P2 est du geste et de
l’organisation ; P3 est de la propreté.

| # | Priorité | Ce qui ne va pas | Ce que ça change |
|---|---|---|---|
| K1 | **P1 · fait** | **L’icône de la PWA sur l’iPhone est noire, rayée rouge, jaune et bleu.** Diagnostiqué : `static/apple-touch-icon.png` et `static/apple-touch-icon-precomposed.png` sont des restes d’un autre projet ; la vraie icône est dans `static/icons/` (carré vert, barres noires). `index.html` référence les deux, et iOS a pris la mauvaise | Servir la vraie icône aux deux adresses, et retirer les fichiers étrangers. Réinstaller la PWA sur l’iPhone ensuite (le cache d’icône est tenace côté iOS) |
| K2 | **P1 · fait** | **L’avis de mise à jour ne s’est jamais affiché, ni sur le Mac ni sur le téléphone.** Cause mesurée le 10 décembre : la version est contrôlée **une fois par jour, à 11 h** (`scheduler.UPDATE_EARLIEST_HOUR`), et `GET /api/update` ne fait que lire le cache (`updates.state`) ; le client, lui, l’interroge **une seule fois au montage** (`useApi`). Une version publiée à 13 h 49 reste donc inconnue jusqu’au lendemain 11 h, sauf en ouvrant Réglages, qui force le contrôle. Constaté sur cette machine : `sched:update_check_at` à 11 h 00, `checked_at` du cache à 18 h 06 (le passage par Réglages) | Trois choses : le serveur contrôle quand on lui demande (cache périmé, contrôle en tâche de fond), le client redemande au retour sur l’app et toutes les heures, et l’avis existe aux deux endroits. Sur le Mac, l’avis de la barre latérale. **Sur le téléphone, une icône dans la barre du haut de l’accueil, à gauche de Téléchargements**, en couleur d’accent, présente seulement quand une version attend |
| K3 | **P1 · fait** | **Un titre d’une liste ne se glisse pas vers le panneau.** La bibliothèque, une playlist, un mix : rien ne s’arme. Seule la carte de Reprendre le fait (`TrackCard`, `usePageDrag` avec le type `track`). Les lignes de liste portent un autre glisser, celui qui dépose dans une playlist, et c’est pour ça qu’il marche. **Décidé le 10 décembre : on l’étend à toutes les listes** (bibliothèque, playlist, mix, album, file, historique, recherche) | Le même glisser de titre partout, sans casser le dépôt dans une playlist : le glisser pose les deux types de données, la cible lit celui qu’elle attend |
| K4 | **P2 · fait** | **Pas de balayage gauche et droite dans le lecteur plein écran** pour passer au morceau suivant ou précédent, alors que Spotify et les autres l’ont | Le geste, avec la garde qui existe déjà pour le balayage vertical de fermeture (ne fermer que si la vue est en haut) |
| K5 | **P2 · fait** | **L’accueil se relit mal.** Un album et un titre de Reprendre ont le même visuel, donc la même lecture ; « Tes playlists » double la barre latérale ; l’ordre ne met pas les mix du jour devant | Réorganisation et rangement ci-dessous, à trancher |
| K6 | **P3 · fait** | La barre latérale annonce « Playlists » alors que les mix personnels y sont aussi | **Fait** : `app.js` écrit « Playlists et mix » |
| K7 | **P3 · rayé** | La poignée de glisser manque sur les lignes d’album (H2) | **Rayé le 10 décembre 2026** : le glisser part déjà de la ligne entière (K3), une poignée sur chaque ligne d’album ajouterait un signe décoratif partout, et Aurélien a refusé l’affordance équivalente pour le panneau (H4b). Rien à faire |
| K8 | **P2 · fait** | **La pochette du Radar de sorties n’est pas la même sur la page d’accueil et sur la page Radar, et elle n’est pas belle.** Sur l’accueil c’est une mosaïque de pochettes de titres ; sur `#/radar`, la même idée mais dessinée autrement, avec un cadre et un fond différents. Aurélien l’a relevé le 10 décembre au soir : « il faut uniformiser tout ça et la rendre plus belle » | Une seule forme, définie une fois (un composant, un jeu de pochettes, un cadre), et servie aux deux endroits ; elle doit tenir à zéro sortie comme avec trois pochettes. Le dessin se juge sur captures aux deux tailles, à côté des autres tuiles de la rangée. **Fait le 10 décembre 2026** : une seule forme, `RadarArtwork` dans `ui.js`, sert la tuile de l’accueil et l’en-tête de sa page ; fond vert franc dans la famille des pochettes de mix, cible au trait décalée à droite, trame de points, et les pochettes des sorties en pastilles dans le coin. **Aucune lettre, aucune initiale** : la pochette est dessinée, donc identique avec ou sans sortie, et le vert a été poussé au delà du vert de la marque, jugé terne en premier jet (demande d’Aurélien le 10 décembre au soir). Mesuré aux deux tailles : même image (trois pochettes), 227 px dans la tuile et 232 px dans l’en-tête au Mac, 152 et 249 px à 402, aucun débordement ; l’ancienne pastille verte de l’en-tête et sa règle CSS sont parties |

**Fait le 10 décembre au soir, en cinq lots parallèles, fusionnés dans `main`.** K1 : les deux fichiers
de la racine sont la vraie icône (même SHA-256 que `/icons/apple-touch-icon.png`, coins `rgb(30, 215, 96)`),
`index.html` ne déclare plus qu’une adresse par taille. K2 : `GET /api/update` réveille un contrôle de
fond quand le cache a plus de trente minutes, le planificateur repasse toutes les quatre heures, le
client redemande au retour sur l’app et toutes les trente minutes, l’avis de la barre latérale est
mesuré visible (223 × 62 px) et l’icône du haut de page sur téléphone apparaît en `rgb(255, 200, 61)`
à 40 × 40, à gauche de Téléchargements, seulement quand une version attend. K3 : un seul glisser porte
les deux types, 31 contrôles sur 31 sur trois listes, 21 sur 31 avec la mutation. K4 : le balayage du
lecteur, 18 contrôles sur 18, geste tactile réel, deux mutations. K5 : l’accueil en quatre sections,
67 et 53 contrôles verts.

## 17. Audit de tenue à 402 px, 10 décembre 2026

Un agent en lecture seule a mesuré treize routes à 402 × 718 (Réglages et ses cinq sections,
Bibliothèque et ses quatre onglets, Téléchargements, Corbeille, Fichiers), sur une base garnie
exprès. Aucun débordement horizontal, aucune erreur JavaScript, contraste minimum 5,26:1, cibles
tactiles à 43 px au pire. Ce qui reste, par gravité.

| # | Gravité | Endroit | Ce qui est mesuré | À faire |
|---|---|---|---|---|
| M1 | **perte · fait** | Corbeille, une rangée | La ligne fixe 247 à 268 px sur 370, il reste 73 px au titre (« Sous la pluie fine » caché à 39,7 %, 88,2 % au dernier jour) et 73 px au sous-titre | **Fait** : l’échéance et le bouton passent sous le texte en dessous de 900 px. Titre et sous-titre à **0 % caché** (contre 39,7 % et 58,5 %), cible « Récupérer » 107 × 44. Parcours à dix-neuf contrôles, deux mutations rouges |
| M2 | **perte · fait** | Téléchargements, le choix d’une version | « Pigalle 2h — reprise au piano par un inconnu très bavard » : 44 % caché, dans le bloc qui sert justement à distinguer les versions | **Fait** : deux lignes, 35 px de haut, **0 % caché** contre 44 % |
| M3 | **faux · fait** | Réglages › Avancé | « yt-dlp 2026.12.06 » et « Relance Melos pour utiliser yt-dlp 2026.12.6 » : deux écritures de la même version, et la phrase demande une relance alors que le bouton proposé est « Mettre à jour » (`restart_required` faux) | **Fait** : aucune version à l’écran, « Moteur de téléchargement » et « À jour, vérifié aujourd’hui » ; la relance ne se dit que si `restart_required`. Côté serveur, `_same_release` compare les nombres, plus les chaînes : plus de wheel retéléchargé pour rien |
| M4 | **fragile · fait** | Bibliothèque, une ligne de titre | Un titre de 62 caractères perdait 46,7 % sur une seule ligne | **Fait** : deux lignes (46,2 % et 52,1 % ramenés à 0 %), la ligne passe de 60 à 68 px, pochette centrée |
| M5 | **fragile · fait** | Barre de navigation, trois routes | Le titre était rogné de 2 px sur 21 (accents des É touchés) | **Fait** : interligne 1,2, 23 px pour 23 px, la barre reste à 52 px et 24 routes balayées sans décalage |
| M6 | **fragile · fait** | Fichiers, « Vérifier à nouveau » | La cible était coupée à 44 × 42 par la barre fixe | **Fait** : marge basse `--s-2`, 44 × 44 mesurés |
| M7 | **fragile · fait** | Fichiers, la case à cocher ; Réglages › Musique, la légende | Contrastes à 1,68:1 et 1,29:1 pour des repères porteurs de sens | **Fait** : jeton `--line-3` à **3,34:1** (mesuré sur les couleurs calculées), « Libre » gagne un filet d’un pixel |
| M8 | **tranché** | Réglages › Avancé | Le nom de l’outil et son numéro, jamais ce que la mise à jour change | **Le numéro disparaît** : le titre dit ce que la ligne fait, le sous-titre dit l’état en français, aucune version à l’écran |
| M9 | **tranché** | Réglages › Lecture | 129 caractères en trois lignes qui énoncent les conditions du balayage de la Corbeille | **On garde le texte** : dans les Réglages, expliquer le comportement est permis (décision du 10 décembre, inscrite dans `DESIGN.md`) |

**Trois « reste » des tableaux sont périmés, vérifiés dans le code le 10 décembre 2026.** A6 garde son
sélecteur (`views/files.js` : « Retrouver le fichier » et « Ce dossier a été renommé ») ; A9 a son
bouton dans Réglages (`views/settings.js` : « Réparer le serveur ») ; A12 a sa feuille au niveau de
l’album (`sheets.js`, entrée du menu d’un album) ; A13 est écrit dans Réglages › Lecture (« Ta file
d’attente est la même sur tous tes appareils »). Restent vrais : la poignée de glisser absente des lignes d’album (H2, K7), et la note de fin de
téléchargement refusée hors `/Applications` (E2, sans objet puisque l’app est installée là). Le bouton
qui ouvrirait le panneau sans glisser (H4b) est **abandonné**, tranché le 10 décembre.

Le §5 garde le détail de chaque point ; cette section dit ce qui est fait, ce qui reste, et dans quel
ordre. Taille : **S** une séance courte, **M** une grosse séance, **L** un chantier à découper.

### Fait depuis l’écriture de cette feuille

Les douze points du brief, plus : migrations de schéma versionnées (`user_version`, schéma 8),
recherche locale FTS5, métadonnées éditables, file d’attente conservée, sauvegarde en archive,
export M3U et CSV, contrôle quotidien des mises à jour, serveur permanent launchd, écoute de passage
et rétention, paroles synchronisées, mix personnels, playlists à règles, bilan annuel, cibles
tactiles de 44 px, focus clavier, feuilles et états alignés (`docs/design-pass.md`).

### A. Robustesse, ce qui sépare de la 1.0

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| A1 | Coupure réseau et retour | **Fait le 7 décembre, publié** : le lien est tenu par `api.js` (sonde `/api/health` toutes les 10 s, 5 s quand il se tait, délais par type d’appel) ; le bandeau se pose en 7,6 s, la lecture est **mise en pause** au lieu d’être laissée au tampon, et au retour le morceau reprend à la position quittée sans rechargement (mesuré : 12,0 s → 12,1 s, même document). Une écriture demandée pendant la coupure dit « rien n’a été enregistré » et ne part pas. Vérifié par l’orchestrateur sur un serveur tué puis relancé, `document` identique (`performance.timeOrigin` inchangé). Bandeau « Le Mac ne répond pas » et nouvelle tentative toutes les 5 s (`api.js`, `app.js`) ; jamais mesuré sur une vraie coupure | L’écran dit ce qui se passe et reprend seul, sans rechargement | S |
| A2 | Téléchargement interrompu | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : au démarrage, `.melos-tmp` est vidé et un job resté en cours repasse en file (`downloader.prepare_startup`) ; mesuré sur un serveur d’essai tué en plein travail (« 1 partial file removed, 1 job back in the queue ») ; `tests/test_files.py` | Un fichier partiel n’entre jamais dans la bibliothèque, et se reprend ou se nettoie | S |
| A3 | Disque plein, fichier corrompu | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : refus sous 200 Mo libres avant d’écrire, `ENOSPC` traduit en « Le disque du Mac est presque plein (il reste N Mo) », fichier reçu illisible (mutagen, moins d’une seconde) supprimé et refusé ; retirer chacun des deux contrôles fait échouer deux tests | Refus propre, message clair, jamais d’écriture à moitié | M |
| A4 | Le Mac s’endort pendant la lecture | **Fait le 8 décembre (Opus 5.5, branche `lot/reveil`), publié.** Mesuré par `scripts/qa_flow_sleep.js` sur un serveur suspendu par `SIGSTOP`/`SIGCONT` (`scripts/qa_sleep.py`), iPhone 402 × 874 (Chromium et WebKit) et Mac 1440 × 900 : le bandeau se pose entre 7 et 15 s ; un morceau diffusé joue son tampon puis se met en pause et reprend au réveil à la position quittée (15,3 → 15,3 s, son en moins de 0,2 s) ; un morceau entier sur l’iPhone finit pendant le sommeil et **le titre suivant part seul au réveil** (0,2 s, depuis 0) au lieu de rester arrêté ; des titres gardés s’enchaînent sans silence. Une reprise refusée faute de geste affiche « Lecture interrompue » avec Reprendre (forme D7). Les écoutes faites pendant la coupure restent sur l’appareil et partent au retour du Mac, une fois chacune, à leur heure réelle (`played_at`, `play_id`, schéma 15) ; l’app relancée pendant le sommeil s’ouvre en 3,1 s (23 s avant, à son réveil). Preuves : 26 parcours verts sur le code final, dont 180 s ; suite 1324 ; quatre mutations vues rouges. Limites dans `docs/ETAT.md` ; à vérifier sur l’iPhone réel | Le morceau reprend là où il était, l’iPhone se rebranche seul | S |

### B. Sauvegarde et restauration

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| B1 | Restauration guidée | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : `POST /api/backup/restore` et bouton « Restaurer » dans la vue Sauvegarde : vérification, refus pendant un téléchargement (409), archive de sécurité de l’état courant écrite d’abord, copie par l’API de sauvegarde SQLite puis migration ; restauration réelle au curl sur un serveur d’essai (200, réglage modifié revenu) ; retirer l’archive de sécurité fait échouer son test | Réinstaller une bibliothèque après un disque perdu, sans ligne de commande | M |
| B2 | Vérification avant remise | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : `backup.verify` refuse un manifeste absent, une base absente, une base dont `integrity_check` n’est pas « ok », une base d’un Melos plus récent, des pochettes manquantes ; retirer le contrôle d’intégrité fait échouer son test (vérifié par l’orchestrateur) | Refuser une archive incomplète avant d’écraser quoi que ce soit | S |
| B3 | Sauvegarde automatique | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : réglage `auto_backup` actif par défaut, une archive par semaine, cinq gardées, six heures d’attente après un échec ; interrupteur dans la vue Sauvegarde ; échéance testée à horloge injectée | Une archive par semaine, gardées 5, sans y penser | S |

### C. Bibliothèque

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| C1 | Fusion d’artistes | **Fait le 7 décembre pour le serveur, publié ; l’écran aussi, vérifié le 9 décembre 2026.** Le carnet disait « reste l’écran », c’était faux : la fiche artiste porte « Fusionner avec… », la feuille liste les autres artistes avec leur nombre de titres, l’aperçu dit ce qui bouge (« « Brume Électrique » disparaît. Ce qui lui appartient rejoint « Hélène Marais » : titres 4, albums 1 ») et une confirmation. **Joué le 9 décembre sur la bibliothèque fictive** : huit artistes, fusion réelle, sept restants, toast « « Brume Électrique » a rejoint « Hélène Marais » », navigation vers la fiche gardée. Aucune preuve n’avait été laissée en décembre, d’où le doute | Fusionner deux artistes, avec aperçu et confirmation | S |
| C2 | Import par glisser-déposer | **Fait le 9 décembre 2026 (Opus 5.5 interrompu à 14:21 par la fin du quota, terminé et vérifié par Prométhée), publié en 0.4.5.** Un dossier ou des fichiers lâchés sur la fenêtre du Mac sont importés par la feuille d’import existante, avec la même progression et les mêmes erreurs ; le dépôt mène à la bibliothèque et y ouvre la feuille. Une adresse distante ou un dépôt vide se refuse sans rien ouvrir. La coque prend le glisser avant WebKit (sinon la page n’a jamais le chemin d’un fichier déposé et WebKit naviguerait vers `file://`) ; un glisser né dans la page reste à WebKit. La coque transmet par `callAsyncJavaScript` et lit `started` / `refused` / `unready` | **Preuves.** (1) Banc natif `MELOS_DROP_TEST=<chemin>`, qui n’a le droit de courir que sur un port d’essai avec `MELOS_DATA` : application construite (`desktop/build.sh`), lancée sur le port 8899 avec un dossier de données jetable, deux tentatives (la page a répondu « unready » au premier rendu, « started » à la seconde), travail d’import « done », huit albums et 32 titres dans le dossier jetable. `--data-dir` et `--music-dir` sont passés au serveur depuis `MELOS_DATA` et `MELOS_MUSIC` pour que le banc n’écrive jamais dans la vraie bibliothèque. (2) Parcours page `scripts/qa_flow_drop.js`, faux pont posé avant le chargement : adresse distante et dépôt vide refusés, dossier local « started », route menée à `#/bibliotheque`, feuille ouverte, travail « done », 32 titres. Mutations rouges puis restaurées à l’octet : filtre d’adresse retiré, navigation menant à l’accueil. (3) `scripts/qa_capture.js` : 58 captures, zéro débordement, zéro erreur JavaScript. **Reste à la main** : le vrai glisser depuis le Finder sur l’application installée, et le dépôt sur une autre vue que la bibliothèque dans l’app réelle | S |
| C3 | Doublons d’import | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : comparaison par chemin réel à l’import (`library._real_path`) : un fichier et un lien vers lui donnent une seule ligne ; retirer la comparaison fait échouer deux tests (vérifié par l’orchestrateur). Pas de fusion proposée : le doublon n’entre simplement pas | Détection par empreinte, fusion proposée | S |
| C5 | Filtre par artiste dans la bibliothèque | **Fait le 7 décembre pour le serveur et pour la vue, publié.** Le carnet disait « reste la vue », c’était faux : `#/bibliotheque?artiste=<id>` affiche une puce « Artiste : X » qu’un clic retire. **Joué le 9 décembre sur la bibliothèque fictive** : filtre sur un artiste, 8 lignes au lieu de 32, puce « Artiste : Hélène Marais », un clic la retire, 32 lignes et retour à `#/bibliotheque` | `?artiste=<id>` côté serveur et côté vue : la bibliothèque montre les titres d’un seul artiste, avec le titre de la page qui le dit et un retour possible | S |
| C6 | Renvois internes depuis la fiche artiste | **Fait le 7 décembre, publié** : la fiche artiste porte une carte « N titres dans ta bibliothèque » qui ouvre la bibliothèque filtrée (avec C-36). La fiche liste déjà ses titres et ses albums, mais rien ne mène à la bibliothèque filtrée : ce sont deux mondes | Une carte « N titres dans ta bibliothèque » en haut de la fiche, qui ouvre la bibliothèque réduite à cet artiste. Même principe pour chaque compteur de la fiche : ce qui est compté devient cliquable | S, avec C5 |
| C7 | Aimer un artiste remplace la cloche du Radar | **Fait le 9 décembre 2026 (Opus 5.5, branche `lot/c7`), publié.** Un cœur dans la rangée de l’en-tête de la fiche artiste, le même bouton que celui d’un album (Mac : après lecture et aléatoire ; iPhone : à gauche du play), sans feuille ni message ; la cloche et « Suivre » ont disparu. Un seul état, `artists.liked` (schéma 16) : Bibliothèque › Artistes montre l’artiste aimé même sans titre, avec un petit cœur devant son compte (« Aucun titre »), et le Radar ne surveille que les artistes aimés (`check_all` lit la bibliothèque ; ses repères `radar_release_date` et `radar_checked_at` vivent sur la ligne de l’artiste). La table `follows` et les routes `/api/follows` sont parties ; `POST /api/artists/<id>/like {liked}` les remplace. Le cœur marche sans réseau : sans catalogue, le premier passage du Radar pose le repère sans rien mettre en file. Migration 16 : chaque abonnement devient un artiste aimé avec sa date de suivi et sa dernière sortie vue, un abonnement sans fiche reçoit la sienne, les sorties déjà repérées suivent l’artiste ; vérifiée sur les 12 bases de référence et sur une base d’essai à deux abonnements (intégrité « ok »). La fusion d’artistes n’efface plus aucun suivi : le cœur et les sorties du Radar passent à l’artiste gardé. Preuves : 1 320 tests ; onze mutations vues rouges (Radar qui ne lit plus le cœur, cœur qui ne pose plus le repère, retrait qui laisse le Radar, bibliothèque qui ne lit plus le cœur, migration qui perd la date, la dernière sortie ou les sorties repérées, nettoyage des orphelins, artiste retiré pendant la vérification, premier passage, fusion) ; appui réel au doigt à 402 × 874 qui fait puis défait les deux effets ; référence de géométrie : seule la fiche artiste bouge (« Suivre » → cœur, aucune boîte déplacée) ; 48 captures sans débordement ni erreur JavaScript. Limite : les sorties repérées d’un artiste qu’on n’aime plus sont oubliées (comme l’ancien désabonnement), et un nouveau cœur repart d’un repère neuf | Un geste, le cœur, au lieu de deux états qui pouvaient diverger | M |
| C4 | Pochettes : choix manuel | **Fait le 7 décembre pour le serveur et pour le geste, publié.** Le carnet disait « reste le geste », c’était faux : le menu ⋯ d’un album porte « Changer la pochette… », le champ fichier est dans la page et l’envoi passe par `POST /api/albums/<id>/cover`. **Joué le 9 décembre sur la bibliothèque fictive** : pochette `c153fe4c…jpg` avant, `b2bbe763…png` après le téléversement d’une image de 1 px ; `cover_locked` empêche la réparation automatique de l’écraser (test serveur) | Choisir la pochette d’un album, sans toucher au fichier audio | S |

### D. Écoute et découverte

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| D1 | File d’attente éditable | **Fait le 8 décembre (Opus 5.5, dans la session), publié** : une poignée sur chaque titre à suivre (page File, panneau du Mac, lecteur plein écran de l’iPhone) ; on la tient et on glisse, la ligne suit et les autres s’écartent, le lâcher décide la place ; la liste défile d’elle-même près d’un bord ; au clavier, les flèches haut et bas sur la poignée déplacent d’un cran et le focus suit la ligne. La flèche « Monter » disparaît ; la croix retire, « Lire ensuite » insère. Prouvé à la souris réelle (Mac) et au doigt (événements tactiles, iPhone) en lisant l’état pendant le geste ; glisser vers le bas dans le lecteur plein écran ne le ferme plus (sans la garde, il se fermait). Mutations : place au lâcher, calcul de la place, garde de fermeture. Limite : sur une très longue file, le panneau du Mac n’en montre qu’une partie, et le glisser se fait dans ce qui est montré | Glisser un titre, retirer, insérer ensuite | M |
| D2 | Vue mensuelle et « en boucle » | **Fait le 8 décembre (Opus 5.5, dans la session), publié** : l’écran « Ton mois » (`#/mois`, `#/mois/AAAA-MM`) reprend les cartes du bilan avec un sélecteur de mois, une courbe par jour (`shapes.days`, ajouté au serveur), le classement des cinq titres et « Créer la playlist « Décembre 2026 » » (la route acceptait déjà `{month}` dans le contrat, plus dans le code : corrigé, testé). On y entre par « Ton mois » en tête de « Reprendre » à l’accueil, ou en touchant une barre des mois du bilan de l’année. Mutations : sans la courbe, sans la route du mois, sans l’alignement des flèches (6,5 px d’écart). **Serveur fait le 7 décembre, publié** : `GET /api/stats?month=AAAA-MM` (le bilan au mois existait déjà par `period=month`, le raccourci et les bornes strictes sont ajoutés) et un créneau de mix « En boucle » (quatorze jours, huit titres au moins). **L’écran du mois a été construit le 8 décembre (`docs/wrapped/month.js`, 143 lignes) puis retiré du routage par H6** : le « reste l’écran » était faux | **Annulé en partie le 9 décembre** : la décision « aucune statistique d’écoute pour l’utilisateur » (H6) retire `#/mois` et le bilan de l’année de l’interface ; la partie « En boucle » reste, et devient l’un des quatre mix (D9). | S |
| D3 | Découvertes de la semaine | **Remplacé le 9 décembre par le mix « Découverte » (D11)** : la page et la rangée de l’accueil décrites ici n’existent plus. **Fait le 8 décembre (Opus 5.5, dans la session), publié** : une rangée « Découvertes » à l’accueil (après le Radar) et la page `#/decouvertes` ; toucher un titre l’écoute, le cœur le garde. Exercé contre le vrai catalogue sur un serveur d’essai : 25 titres, un titre écouté est téléchargé non aimé, un titre gardé est téléchargé aimé, la lecture continue. Le contexte « Depuis » était écrit en dur à « Recherche » pour tout titre téléchargé puis joué (albums, artistes compris) : `downloadAndPlay` reçoit maintenant le contexte de sa page. **Serveur fait le 7 décembre, publié** : `GET /api/discoveries` : cinq artistes d’affinité, artistes liés au catalogue, titres absents de la bibliothèque et de la semaine précédente, forme identique à celle du catalogue (les deux gestes existants s’y appliquent). Retirer l’exclusion de la semaine précédente fait échouer son test. Jamais exercé contre le vrai catalogue. **La page existait (`static/js/views/discoveries.js`, 123 lignes, commit `98bfd71`) avant d’être supprimée par le mix Découverte (`ecbb94a`)** : le « reste l’écran » était faux | néant | S |
| D4 | Recherche par paroles | **Fait le 8 décembre (Opus 5.5, jalon programmé), publié** : dans Recherche, une phrase de trois caractères ou plus fait apparaître « Dans les paroles » sous les titres de la bibliothèque et avant le catalogue (la section arrive en 10 ms et ne déplace rien quand le catalogue répond) ; chaque ligne montre pochette, titre, artiste et le vers entre guillemets, la phrase cherchée en craie ; un vers long est coupé avant la phrase pour qu’elle reste visible sur deux lignes ; un titre déjà montré dans la bibliothèque n’y revient pas. Le serveur rend `parts` (morceaux du vers, `match` vrai sur les mots cherchés, accents et casse ignorés). Preuves : parcours réel aux deux tailles sur la bibliothèque fictive, 6 tests, mutations sur le seuil, les accents, la phrase d’un seul tenant, le doublon et la coupe. Limite : seuls les titres aimés dont les paroles sont déjà récupérées se trouvent (feuille « Paroles » ou balayage d’un titre par minute) ; un titre aimé à l’instant n’est pas encore cherchable. **Serveur fait le 7 décembre, publié** : index plein texte `lyrics_fts` (schéma 12), rempli à la récupération des paroles et rattrapé au démarrage ; `GET /api/search/lyrics?q=` sur les titres aimés, la ligne qui contient la phrase ; balayage poli d’un titre aimé par minute. Retirer le filtre des titres aimés fait échouer son test | néant | S |
| D9 | **Un seul mix quotidien, fait d’un mélange, et quatre mix en tout.** Décidé par Aurélien le 9 décembre : les trois mix du jour se ressemblaient trop et l’écoute d’un seul genre ne permet pas de les distinguer par thème ; il n’en veut donc qu’**un seul**. **Pondération corrigée le même jour** : une moitié de titres déjà en rotation faisait double emploi avec « En boucle », il veut donc « un peu moins » de ce qu’il écoute beaucoup, et une part plus large ailleurs. La liste des mix est : **Mix quotidien** (le mélange), **En boucle** (les plus écoutés récemment), **Nouveautés** (D10), **Découverte** (D11). La façon de faire de Spotify confirme le choix d’un mix unique : leurs mix du jour sont un mix par groupe de goûts, et le groupe est le genre | **Fait le 9 décembre (Opus 5.5), branche `lot/d9`, publié** : un seul « Mix quotidien » (créneau 1) ; « Mix quotidien 2 » et 3 et « Redécouvertes » disparaissent, et un jour tiré par l’ancien code est refait à la première lecture. Mesuré sur une bibliothèque fictive de 136 titres avec un historique fabriqué (`tests/test_daily_mix.py`, 8 tests) : 45 entrées, 33,3 % de titres qui tournent, 24,4 % de délaissés, 24,4 % de peu explorés, 17,8 % de découvertes ; zéro titre en commun avec « En boucle », « Nouveautés » et la sélection de la semaine ; même tirage deux fois le même jour, autre tirage le lendemain. Mutations vues rouges : En boucle retiré de l’exclusion (4 tests), graine sans la date, découvertes collées, tête de mix non familière. **Limite mesurée sur la vraie bibliothèque (68 titres, tous ajoutés depuis moins de 21 jours)** : « Nouveautés » les prend tous, et la règle « aucun titre en commun » ne laisse rien au quotidien, qui n’apparaît pas tant que la bibliothèque n’a pas de titres plus anciens. Les découvertes s’affichent à leur place sur la page du mix depuis D11 | Un mix de 40 à 60 titres (ou deux heures et demie), composé par parts : **un tiers** de ce qui tourne ces deux dernières semaines, **hors les titres déjà retenus par « En boucle »** (les deux listes ne se recouvrent jamais) ; **un quart** de titres aimés délaissés depuis deux mois ; **un quart** de titres entamés une ou deux fois et de discographies d’artistes aimés peu parcourues ; **un sixième** de découvertes chez les artistes liés. L’ordre commence par deux titres familiers, ne place jamais deux découvertes de suite, et aucun titre du quotidien ne se retrouve dans les trois autres mix le même jour. Le tirage est figé par la date : le mix ne bouge pas de la journée et change à minuit. Si la bibliothèque ne fournit pas de quoi remplir, le mix prend ce qu’il y a et le dit, sans emprunter aux autres mix. **Ajusté à l’intégration du 9 décembre** : le quotidien n’exclut « Nouveautés » que si la bibliothèque a de quoi remplir les deux, sinon une bibliothèque neuve n’avait aucun mix quotidien ; « En boucle » reste toujours exclu. **Corrigé le même jour par Aurélien** : « En boucle » et le quotidien partagent leurs titres, le tiers « ce qui tourne » étant par nature dans les deux (décision au §15) | M |
| D10 | « Nouveautés » se cale sur un mois et sur les derniers ajouts | Tranché par Aurélien le 9 décembre : garder une fenêtre, mais d’un mois, **et** les 30 derniers titres ajoutés, ce qui donne le plus des deux. Aujourd’hui la fenêtre est de 21 jours et le mix disparaît quand la bibliothèque n’a pas bougé | **Fait le 9 décembre (Opus 5.5, branche `lot/d10`), publié** : « Nouveautés » prend les titres ajoutés depuis 30 jours ou les 30 derniers ajoutés, le plus grand des deux ensembles, du plus récent au plus ancien ; le mix reste tant que la bibliothèque compte cinq titres, même sans ajout depuis un mois. Sous-titre : « Les derniers ajouts à la bibliothèque ». Distinct du Radar, qui suit des artistes. Preuve : `tests/test_mixes.py`, quatre tests neufs (bibliothèque immobile depuis 40 jours → 30 titres ; 40 ajouts du mois → les 40 dans l’ordre ; mois court → les 30 derniers ; bibliothèque vide → rien) ; mutations : fenêtre de 21 jours seule (rouge), « plus petit des deux » au lieu du plus grand (rouge) ; bibliothèque fictive : 32 titres tout juste importés → 32, les mêmes vieillis de 40 jours → 30. Limite : la taille n’a pas de plafond, comme avant (un mois de 300 ajouts donne 300 titres) | S |
| D11 | **Les découvertes deviennent un mix hebdomadaire, pas une page.** Décidé par Aurélien le 9 décembre : la logique des découvertes lui plaît (« c’est très bonne idée, ça a l’air assez fonctionnel »), mais la page « Découvertes » est « un peu bizarre ». Il veut un **mix Découvertes**, actualisé chaque semaine, qui mélange de nouveaux artistes et des titres plus anciens d’artistes liés à ceux qu’il aime, y compris des morceaux qu’il connaît sans les avoir aimés | **Fait le 9 décembre (Opus 5.5), branche `lot/d11` sur `lot/d9`, publié** : le mix « Découverte » (créneau 7) ferme la liste des mix ; la page `#/decouvertes`, sa route et la rangée de l’accueil sont retirées. Ordre tiré par la semaine ISO, le même du lundi au dimanche ; aucun créneau sans réseau ni sélection gardée. Sa page, et celle du mix quotidien, montrent les découvertes en lignes alignées sur les titres de la bibliothèque, toucher écoute, le cœur garde, et la lecture du mix télécharge chaque découverte deux titres avant son tour. Preuves dans `docs/ETAT.md` (8 tests, 4 mutations dont la graine sur le jour, parcours navigateur, géométrie sans écart). **Limites** : jamais exercé contre le vrai catalogue ; « des morceaux qu’il connaît sans les avoir aimés » n’est pas fait, la sélection écarte toujours tout titre présent dans la base, aimé ou non (à décider : faut-il y laisser entrer les titres écoutés sans like ?) ; les titres populaires des artistes liés sont déjà de toutes les époques, pas seulement des sorties. La sélection reste celle de `discoveries.py`, règles inchangées | **Fait le 9 décembre 2026 (D11b puis D11c), D11b publié en 0.4.6, D11c en 0.4.7.** D11b : un titre entendu une à trois fois sans like redevient éligible, registre `discoveries:proposed` de douze mois, sorties récentes devant. D11c (Opus 5.5, branche `lot/d11c`) : deux familles, 70 % d’artistes inconnus (deux titres au plus chacun, tirés parmi leurs six plus populaires) et 30 % d’artistes connus (tout artiste aimé, dont un titre est aimé ou écouté ces trente jours, pas seulement les cinq d’affinité ; trois à cinq titres, à tour de rôle d’une semaine sur l’autre). Rangs tirés au lieu de 1, 4 et 7 ; une famille qui manque laisse l’autre compléter ; le catalogue n’est interrogé que jusqu’à couvrir la part. **Preuves** : sept mutations vues rouges (part, plafond, rotation, source élargie, complément, rangs, nombre par artiste), 1 390 tests. Le mix quotidien garde sa propre part de découvertes, inchangée | M |
| D13 | Masquer un titre | **Fait le 9 décembre 2026** : publié en 0.4.11 depuis l’album, étendu le soir même à toute ligne, publié en 0.4.11 et 0.4.12 (l’œil barré). Un titre masqué s’éteint et porte un cœur barré partout ; « Lire », « Aléatoire », « Tout lire » et le titre suivant le sautent, un clic sur sa ligne le joue ; il sort des quatre mix et de la découverte. Il reste dans la bibliothèque, garde son fichier. Preuves : `tests/test_mute.py` (serveur), `tests/test_muted_queue.py` (la règle de la file, trois mutations vues rouges), `scripts/qa_flow_mute.js` (Lire, Aléatoire de l’en-tête, clic sur une ligne masquée, état dans la bibliothèque, remise ; deux mutations vues rouges) | Un titre qu’on ne veut plus entendre se tait partout, sans quitter la bibliothèque | S |
| D12 | Le récap annuel façon Wrapped, pour décembre, et pas avant | Demandé par Aurélien le 9 décembre, « beaucoup plus loin » et « pas la priorité » : une apparition sur l’accueil ou une petite fenêtre qui dit que le récap de l’année est là, puis une découverte **étape par étape, comme des stories**, qui révèle les chiffres un par un avec de l’animation, et non la page qu’on fait défiler aujourd’hui. Il l’a vu en vidéo le 9 décembre : le contenu et la mise en page tiennent, c’est la forme qui manque. La vue `#/bilan`, `melos/stats.py` et l’affiche partageable existent déjà et restent dormants jusque-là (H6) | Une expérience en étapes, une carte à la fois, animée, avec le geste d’avancer et de reculer, ouverte depuis l’accueil une fois par an en décembre, et une seule fois : elle ne revient pas tant qu’on ne la demande pas. Le partage de l’affiche reste. Contrainte : la même chose doit rester lisible sans animation, et rien ne doit tourner en boucle sur un écran laissé ouvert | L |

### E. Application macOS

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| E1 | Menu et raccourcis de lecture | Menu « Lecture » de la coque macOS : Lecture ou pause (Espace), Précédent (⌘←), Suivant (⌘→), Volume plus et moins (⌘↑, ⌘↓), Rechercher (⌘F). Dans un champ de saisie la page garde ses raccourcis : l’entrée se désactive pendant la frappe et les flèches rendent la main au curseur. **Fait le 7 décembre, publié** ; prouvé par le build et l’application lancée (menu lu par l’accessibilité, Recherche ouverte par le menu, volume 0,60 → 0,65 lu par `/api/player`, une espace tapée dans le champ ne lance pas la lecture). Les flèches n’ont pas été éprouvées en frappe réelle. | Espace, précédent, suivant, volume, recherche | S |
| E2 | Notification de fin de téléchargement | **Fait le 7 décembre, publié** : la coque suit `GET /api/downloads` et annonce ce qui vient de passer à `done` (« Méridien » est prêt · Brume Électrique · Atlas). Limites : macOS refuse l’affichage à une copie lancée hors `/Applications` (refus écrit au journal), donc la bannière reste à voir après signature (E3) ; l’annonce renvoie à la bibliothèque et non à l’album ; une file terminée application fermée ne notifie pas. | Une notification discrète quand un album est prêt | S |

### F. iPhone réel

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| F1 | Écran verrouillé et commandes | **Vérifié par Aurélien sur son iPhone, 8 décembre** : téléphone verrouillé, pochette, progression et commandes répondent, la musique continue écran éteint, et la PWA installée se comporte comme une application | Un seul contrôle à refaire, après le lot hors ligne : que le morceau vienne du stockage du téléphone et non du Mac change la source audio, donc la question | fait |
| F2 | Hors ligne en HTTPS | Fait côté machine, vérifié le 7 décembre : Tailscale est installé, le Mac et l’iPhone sont appairés, et `tailscale serve` publie déjà Melos en HTTPS sur `https://macbook-pro-de-aurlien-1.tail9cb260.ts.net` vers `127.0.0.1:8642` **Installée depuis cette adresse sur l’iPhone (Aurélien, 8 décembre)** et elle s’ouvre sans le Mac ; c’est la seule façon dont Aurélien utilise l’app sur mobile, avec aussi la possibilité de l’ouvrir dans Safari | Rien : le chemin du hors ligne est en place | fait |
| F3 | Écran d’accueil | **Vérifié par Aurélien, 8 décembre** : sur l’écran d’accueil avec son icône, elle s’ouvre en plein écran, sans barre de navigateur | Rien | fait |

### G. Qualité

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| G1 | Contrastes mesurés | **Mesuré le 7 décembre** (`docs/design-pass.md`) et **tranché par Aurélien le même jour** : 43 couples relevés, 40 au-dessus de leur seuil, les trois restants sont **gardés tels quels**. Le libellé `MIX` d’une jaquette cobalt (3,22) a été montré en capture, à 100 % d’opacité et sur deux bleus plus profonds ; il juge l’actuel parfaitement lisible, et assombrir le cobalt aurait touché toutes les bandes bleues de l’application. `tests/test_contrast.py` garde les 43 couples et refuse toute baisse. Non mesurés : textes sur pochette, verre dépoli, états désactivés par opacité, image de partage du bilan. Trois couleurs vivent hors des jetons (mini-lecteur, toasts d’erreur, erreurs de téléchargement) | Texte lisible partout, y compris en plein soleil | S |
| G2 | QA visuelle avec référence | **Fait le 7 décembre, publié** : `scripts/qa_reference.js` mesure 18 sélecteurs et les compteurs sur 20 routes × 2 tailles, `scripts/qa_compare.py` compare à `docs/qa-reference.json` (60 Ko, lisible en diff), tolérance 2 px, sortie 1 en nommant route, taille, élément et les deux valeurs. Déterminisme prouvé (quatre captures identiques, et la mienne sur un autre dossier de données : 40 mesures, aucun écart) ; mutation prouvée (`.mixes` décalé de 40 px → 2 écarts nommés ; bouton retiré → 6 écarts). 30 captures sans débordement ni erreur JS | Comparer à une référence et voir ce qui a bougé | M |
| G3 | Couverture des routes | **Fait le 7 décembre, publié** : `tests/test_contract.py` fige 110 routes (forme de succès) et 189 cas d’erreur sur 91 codes, avec deux tests méta qui refusent une route sans test comme une entrée fantôme ; `tests/test_contract_doc.py` compare le contrat écrit au routeur dans les deux sens, et l’inventaire des 110 routes est entré dans `docs/contrat.md`. Preuves par mutation : route retirée, clé racine renommée, code d’erreur changé, chacun fait échouer le test attendu. Restent hors table, et c’est motivé : `internal`, `too_large`, `network_denied`, `bad_origin` (transverses ou testés ailleurs), les codes Spotify (faux réseau), `csv_invalid`, `invalid_settings`, `service_refused`, et trois cas qui passent par le même helper déjà couvert. Défaut trouvé au passage et corrigé : `/api/library/verify` rendait 500. | Un test par route et par code, mutation vérifiée | M |
| G4 | Styles en ligne des vues | **Fait le 7 décembre, publié** : 129 `style=${…}` dans `static/js` tombent à 18, toutes calculées à l’exécution (`--lead`, `--p`, `--v`, `--h`, largeurs en %), listées dans le compte rendu du lot. Géométrie identique : `qa_compare.py` rend « Aucun écart : 40 mesures identiques » sur le même arbre avant et après, 42 captures sans débordement ni erreur JS, suite complète verte. Un jeton ajouté, `--danger-soft`, noté dans `DESIGN.md`. Une quarantaine de valeurs en pixels dans le JS | Tout par les jetons, plus simple à faire évoluer | M, sans gain visible |
| G5 | Le surtitre des en-têtes disparaît, cadre et texte | **Fait le 9 décembre 2026 (lot `r5`), publié** : le libellé quitte les six vues qui le portaient (mix du jour, mix d’artistes, playlist, aperçu d’un import Spotify, et les vues dormantes du mois et de l’année), aucune exception gardée ; le CSS mort des cartes de genre part avec lui ; `tests/test_header_surtitle.py` refuse son retour. **Le surtitre des en-têtes disparaît, cadre et texte.** Décidé par Aurélien le 9 décembre : « ce truc-là, j’en veux plus aucun, nulle part », et « il n’y a même pas besoin d’avoir de mots ni de texte à cet endroit-là ». Le cadre gris vient d’une collision de classes (`.kind` sert aux cartes de genre et au libellé d’en-tête) : mesuré 864 × 37 px de fond `#17181b` sur `#/mix/1`. Sa décision porte aussi sur le texte : le libellé « Mix du jour », « Artiste », « Playlist » n’est plus nécessaire en tête de page | Le libellé et son cadre quittent toutes les pages. Une exception ne se garde que si elle porte une information réelle et introuvable ailleurs (le type d’une sortie de catalogue, par exemple) : elle est alors listée page par page avec sa raison, sinon elle tombe aussi | S |
| G6 | Les pages larges sont à repenser, pas seulement à réaligner | **Tranché par Aurélien le 9 décembre : aucune des trois directions.** Constat d’origine : sur un Mac de 1 920 px, l’en-tête de la fiche artiste s’arrête à 55 % de la largeur et laisse un vide à droite. Le lot `r5` a rendu trois directions sans rien appliquer (`docs/captures/r5/g6/`, détail dans `docs/design-pass.md` § G6) : A colonne commune de 1 200 px, B bandeau flouté, C deux colonnes. B est écarté parce que Deezer ne donne qu’une photo par artiste : le bandeau serait la photo ronde agrandie et floutée derrière elle-même. La construction actuelle reste, et le vide à droite de l’en-tête reçoit les titres aimés de l’artiste (G8) | Rien de plus que G8 ; les planches restent comme trace | néant |
| G7 | Nouveau logo, et la fin du motif à trois bandes | **Fait le 9 décembre 2026 (Opus 5.5, branches `lot/g7` à `lot/g7d`), publié en 0.4.7.** Le motif des trois bandes a quitté l’interface : plus aucune bande dans les vues, le CSS ni les états vides ; le chargement est l’anneau `Ring` ; la puce « Depuis » n’a plus que le nom. La pochette d’une playlist est la mosaïque de ses quatre premiers albums **ajoutés** (quatre en deux sur deux, trois avec une case de surface, deux en moitiés, un seul, aucun : la pochette de remplacement, aplat mat de la teinte et initiale en craie, 4,7:1 au plus bas), partout où elle s’affiche (barre latérale, bibliothèque, accueil, feuille d’ajout, panneau, en-tête). Le serveur trie désormais par date d’ajout : réordonner au glisser ne rebat plus la mosaïque. La jaquette d’un mix garde son aplat vif et son numéro, avec un dessin déterministe (grand disque, anneau, petit disque noir, trame de points) tiré de l’identifiant du mix. **Preuves** : `tests/test_no_bands.py` (mutation : une bande remise dans l’état vide le fait rougir), `tests/test_playlist_mosaic.py` (rouge avant la correction du tri, vert après), parcours `scripts/qa_flow_g7.js` sur les cinq cas, barre latérale et bibliothèque (mutation : le cas « trois » retiré, il échoue), 58 captures sans débordement ni erreur JavaScript, référence de géométrie régénérée (28 écarts, tous expliqués : −30 px des états vides sans bande, −3 px du bloc artiste iPhone). **Jaquettes de mix, reprises le soir même à la demande d’Aurélien** : tout le texte (numéro, « Mix », nom) est blanc, sur un fond de jaquette propre à chaque encre, foncé juste assez pour tenir 3:1, le seuil du grand texte (`JACKET` de `fmt.js`, le soleil glisse vers l’orange vif plutôt que de virer à l’ocre) ; le texte tient le haut à gauche et les formes le bas sans jamais y monter, d’où un nom (« Découverte ») qui ne mord plus sur la trame de points. Le petit « Mix » de 12 px est sous le seuil strict du petit texte, choix assumé. **Logo, choisi par Aurélien le 9 décembre au soir : l’égaliseur C**, cinq barres posées sur une ligne dont les sommets dessinent le M ; **noir sur une tuile verte `#1ed760`, le vert de Spotify actuel** (choix d’Aurélien le 9 décembre 2026 au soir, après planches de six couleurs ; le fond sombre essayé entre-temps est abandonné). L’app étant personnelle et locale, la ressemblance avec Spotify est assumée. Dans la barre latérale du Mac et l’en-tête de l’iPhone, la tuile puis le mot Melos ; sur le Mac, les flèches d’historique à droite. Une seule géométrie, `scripts/make_icons.py`, pour les sept icônes (rendues en PNG par `scripts/render_icons.js`), la marque à côté du mot Melos (`Logo`, `ui.js`) et l’icône du Mac ; les réalisations D, E, F restent en planches (`docs/design/g7/egaliseur/`). À 16 px, le M se lit moins bien que les bâtons : limite connue de C, montrée en planche. **Seconde reprise des jaquettes** : plus de disque noir ; le nom prend la largeur de la jaquette (la taille où « NOUVEAUTÉS » la remplit) et se centre (« EN BOUCLE » : 27 px de chaque côté, mesuré au pixel), « MIX » est centré sous le numéro, à sa largeur ; tout se mesure à la largeur de la jaquette, donc les proportions tiennent de l’accueil à l’en-tête. `qa_flow_g7.js` contrôle 64 dessins (texte blanc, largeur de « MIX », nom sur une ligne, aucune forme sous le texte), deux mutations vues rouges. **Barres passées au blanc le 16 décembre 2026, décision d’Aurélien (option A de `docs/design/icone-sombre/`)** : quand l’écran d’accueil de l’iPhone ou le Dock du Mac passent en sombre, le système assombrit le fond de l’icône et garde la clarté du signe, donc les barres noires y devenaient noires sur noir (contraste 1,1:1 mesuré par le moteur d’icônes de macOS). Une web app n’a qu’une image, sans variante sombre possible : seule la couleur des barres pouvait régler le défaut. La tuile, la géométrie et les proportions ne changent pas ; les barres passent de `#141518` à `#FFFFFF` (blanc pur, celui de la planche), partout : les sept icônes servies, les deux copies Apple de la racine, la source SVG, l’icône du Mac (`icon-macos-1024.png`, que `desktop/build.sh` embarque) et la marque de l’interface (`--logo-ink` de `melos.css`, barre latérale du Mac et en-tête de l’iPhone). **Preuves** : icône du Mac rendue par `scripts/icon_appearance.sh`, contraste des barres sur la tuile 1,7:1 en clair et 13,8:1 en sombre (8,2 et 1,1 avant) ; `tests/test_icon_ink.py` lit les pixels des huit PNG servis, les sources SVG et la marque, trois mutations vues rouges (`INK` noir, `.mark` en noir, un ancien PNG remis) ; géométrie identique (38 mesures, aucun écart, avant et après sur le même dossier) ; sur les captures de la marque, seuls les pixels des barres changent ; planches `apparence-mac-option-a.png` et `marque-avant-apres.png`. Prix accepté : en mode clair, le blanc sur vert vif est doux (1,7:1 sur l’icône, 1,9:1 dans la marque), les barres se lisent par leur forme. L’icône déjà posée sur l’iPhone garde l’ancienne image : la retirer et la remettre depuis Safari | Rien : la couleur du logo se change en deux paires qui vont ensemble, `BG` de `make_icons.py` avec `--logo` de `melos.css`, `INK` avec `--logo-ink` | L |
| G8 | La fiche artiste sur Mac : un en-tête plus grand, et les titres aimés dans la droite de l’en-tête ; le cœur devient l’icône de la Bibliothèque | **Fait le 9 décembre 2026 (Opus 5.5, branche `lot/g8`), publié en 0.4.4.** Sur Mac, la photo passe de 232 à 272 px (la hauteur de la jaquette d’un mix, 269 px) et le nom garde la taille des titres de collection. L’encart gris disparaît ; un bloc sans fond ni cadre occupe une troisième colonne de l’en-tête, calé sur le bord droit des lignes de titres : cœur et nombre en condensé (le chiffre posé sur la ligne de base du nom, à 0,5 px près), puis, sur la hauteur de la rangée de commandes, les pochettes des titres likés (une à trois, sans doublon), « titres likés › » et les trois plus écoutés ; tout le bloc ouvre la Bibliothèque filtrée sur l’artiste. À zéro : cœur vide, « 0 titre liké », même hauteur, sans lien. Aucune route nouvelle : une seule requête `GET /api/tracks?artist=…&sort=plays&limit=24`. iPhone : la fiche ne bouge pas, le bloc se pose sous les commandes, centré, sans pochettes. Le cœur remplace le pictogramme de la Bibliothèque (onglet, barre latérale, deux boutons d’état vide), plein quand la Bibliothèque, un album ou un artiste est ouvert. **Mesures** (largeur × hauteur occupées par l’en-tête, avant → après ; mix pour comparaison) : 1 280 px, 696 × 232 → 968 × 272 (mix 639 × 269) ; 1 440 px, 750 × 232 → 1 128 × 272 (mix 639 × 269) ; 1 920 px, 813 × 232 → 1 584 × 272, soit 51 % → 98 % de la page (mix 684 × 269). **Preuves** : `scripts/qa_flow_artist_header.js` (1 440 et 1 920 px, 402 × 874 ; cinq mutations rouges, dont l’ancien encart remis sous l’en-tête) ; `tests/test_library_heart.py` ; 58 captures sans débordement ni erreur JavaScript ; captures avant et après dans `docs/captures/g8/` (402, 1 280, 1 440, 1 920 px, artiste à 4 titres likés et à zéro, plus la page étroite à 1 100 px). **Géométrie**, comparée à une capture du commit de départ sur le même dossier de données : seule `/artiste/1` bouge. À 1 440 px, l’en-tête passe de 272 à 312 px (photo de 272), l’encart de 56 px et sa marge disparaissent, donc la première section remonte de 36 px. À 402 px, l’en-tête gagne 62 px (le bloc y entre) et la section remonte de 6 px ; « hauteur d’une ligne 56 → 60 » vient de ce que la première ligne mesurée était l’encart, c’est maintenant un titre. **Limites** : à 1 280 px, un nom long (« Brume Électrique », « Hélène Marais ») passe sur deux lignes équilibrées, parce que la colonne du nom perd la largeur du bloc ; la pile de trois pochettes n’a été vue qu’avec des pochettes injectées dans la page (`docs/captures/g8/apres-1440-trois-pochettes-injectees.jpg`, nombre « 128 » injecté aussi), la bibliothèque fictive n’ayant qu’un album par artiste. Demandé par Aurélien le 9 décembre, en tranchant G6. Sur Mac, l’en-tête de la fiche artiste (photo, nom, lecture, aléatoire, cœur, ⋯) n’occupe qu’environ un tiers de la largeur et laisse un vide à droite ; sous lui, un encart gris « ♥ 4 titres likés › » (`static/js/views/artist.js:218`), de la même famille que les surtitres retirés par G5. Son mot : « beaucoup plus qu’un encart avec juste un icône de cœur et marqué 4 titres likés », « un truc bien designé, beau ». Les pages de mix, d’album et de playlist ne le gênent pas : « ça me paraît assez rempli ». Sur iPhone, la fiche artiste lui convient (« je la trouve très bien »). La Bibliothèque est la liste des titres aimés (`melos/library.py`, décision D4). **À retoucher, décidé le 9 décembre au soir** : le bloc de droite perd les trois titres cités et le « … », garde le nombre renforcé et les mini-pochettes, et se recompose. Consigne dans `docs/design-pass.md` **G8b fait le 9 décembre 2026 (Opus 5.5, branches `lot/g7` à `lot/g7d`), publié en 0.4.7** : plus aucun titre cité ; le chiffre passe à 72 px à 1 440 (64 à 1 280, 88 à 1 920) ; sur la rangée des commandes, quatre pochettes des derniers aimés et « titres likés › », même haut et même hauteur que le bouton de lecture (248 px, 56 px, mesurés). `qa_flow_artist_header.js` gagne trois règles (aucun titre, quatre pochettes au plus, alignement), deux mutations vues rouges **Repris le soir même à la demande d’Aurélien** : un bloc carré, la première ligne « ♥ 16 TITRES LIKÉS › » d’un seul tenant (la flèche en pastille au bout), et dessous les quatre pochettes côte à côte, exactement de la largeur de la première ligne ; le bas des pochettes est celui du bouton de lecture (mesuré à 1 280, 1 440 et 1 920 px). Le parcours vérifie aussi la largeur et l’alignement ; la flèche est une flèche au trait de la hauteur des capitales de « titres likés », centrée sur elles (mesuré au dixième de pixel), au bout de la ligne, sur le bord droit de la dernière pochette | **Confié à Opus 5.5, lancé à la main par Aurélien.** Sur Mac : la construction de la page reste ; l’en-tête grandit un peu, en largeur comme en hauteur, pour peser comme celui d’un mix, sans forcément grossir le nom (sa taille est celle de tous les titres de page, c’est surtout la photo qui grandit, à l’agent de juger). L’encart gris disparaît ; les titres aimés de l’artiste s’installent dans l’espace qui reste à droite de l’en-tête, avec le cœur et leur nombre, et mènent à leur liste ; pas de cadre gris, pas de surtitre. **Zéro titre aimé s’affiche aussi, et reste beau** : le bloc ne disparaît pas et ne casse pas la page. Sur iPhone, rien ne se refait : la fiche reprend seulement le nouveau traitement des titres aimés, à la place qui lui convient. Album, playlist et mix ne changent pas. Partout où l’icône `library` désigne la Bibliothèque (barre latérale, onglets de l’iPhone, boutons), elle devient le cœur ; le libellé « Bibliothèque » reste. Preuves : captures avant et après à 402, 1 280, 1 440 et 1 920 px, sur un artiste à plusieurs titres aimés et un artiste à zéro ; référence de géométrie sans autre écart que ceux annoncés | M |

### H. Deux panneaux et gestes

La demande du 7 décembre : sur Mac, une **barre latérale à droite** qui prend le relais de la feuille
selon ce qu’on fait, et des gestes qui s’appuient dessus. Le milieu se rétrécit proprement.

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| H1 | Panneau de droite polyvalent | **Fait le 7 décembre, publié** : panneau de droite à trois contenus (paroles, file, morceau en cours), ouvert depuis la barre ; la colonne centrale passe de 960 à 820 px à 1440 sans rien couper. Toute action secondaire ouvre une feuille centrée : paroles, visuels, options, file | La page se rétrécit et le panneau s’ouvre à droite : paroles pendant qu’on lit, visuels du morceau, playlist ouverte en parallèle. Sur téléphone, même contenu en feuille. | L |
| H2 | Glisser un titre vers le panneau | **Fait le 8 décembre (Opus 5.5, lot `panneau`), publié** : quand une playlist modifiable est ouverte dans le panneau, une ligne de titre de la page centrale se glisse à la souris jusqu’à lui ; pendant le geste, une zone « Déposer pour ajouter » apparaît en bas du panneau et son bord s’allume au survol ; au lâcher, le titre s’ajoute (route d’ajout existante), le toast d’ajout le dit, la liste défile jusqu’à lui et sa ligne s’allume. Lâché ailleurs, rien n’est ajouté ; un album dans le panneau ne propose aucun geste. Repli clavier : « Ajouter à « Nom de la playlist » » dans le menu ⋯ du titre. Preuve : `scripts/qa_flow_panel.js`, 34 contrôles sur 34 en WebKit et en Chrome à 1440 × 900, souris réelle (bouton enfoncé, dix déplacements, état lu avant de relâcher), chaque ajout lu côté serveur (`GET /api/playlists/<id>`) ; mutations : un dépôt qui n’ajoute rien (7 contrôles rouges), un dépôt accepté hors du panneau (2). **Limites** : se glissent les lignes `TrackRow` (Bibliothèque, artiste, playlist, recherche locale) ; les lignes de la page d’un album (`AlbumRow`, `views/album.js`), de la fiche catalogue et de la page File ne se glissent pas encore (une ligne à ajouter dans `AlbumRow` : `...useTrackDrag(track)`, fichier hors du périmètre du lot). Rien sur iPhone, où il n’y a pas de panneau. Ajouter à une playlist passe par une feuille et une recherche dans la liste | Une playlist ouverte dans le panneau, et un clic-glisser depuis la bibliothèque l’alimente. | L, dépend de H1 |
| H3 | Deux pages à la fois | **Fait le 8 décembre (Opus 5.5, lot `panneau`), publié** : sur Mac à partir de 1 100 px, un album ou une playlist s’ouvrent dans le panneau de droite pendant que la page du centre reste où elle est : clic droit sur une carte, une ligne de la barre latérale ou l’en-tête de la page, puis « Ouvrir dans le panneau » ; ⌥-clic et ⌥-Entrée sur le lien le font directement. Dans le panneau : pochette, nom, détails, lecture d’un appui (titre ou tout), une piste absente se télécharge et se joue, et « Ouvrir la page » passe la page au centre. Le panneau garde sa page en changeant de page au centre et au rechargement ; sous 1 100 px la page s’ouvre au centre comme avant, et l’iPhone ne change pas. Preuve : le même parcours (navigations, rechargement, Échap, ⌥-Entrée, « Ouvrir la page », 1 000 px puis retour à 1 440) ; mutation : un panneau qui se ferme au changement de page arrête le parcours. Panneau fermé, référence de géométrie sans écart (40 mesures) ; panneau ouvert sur une playlist puis un album, douze routes à 1 440 et 1 180 : aucun débordement, la page centrale finit au bord du panneau, aucune erreur JS. Le clic droit sur le nom d’album d’une ligne de titre rend le menu du titre (le panneau le lui prenait ; reproduit, corrigé, mutation). **Limite** : une piste d’album absente de la bibliothèque, téléchargée puis jouée depuis le panneau, n’a pas été exercée (la bibliothèque fictive n’a pas de fiche catalogue). Une seule page ; quitter la bibliothèque perd le contexte | La page centrale garde la bibliothèque, le panneau tient l’album ou la playlist consultée. | M, dépend de H1 |
| H5 | Barre de lecture comme poste de commande | **Fait le 7 décembre, publié** : une icône paroles dans la barre de lecture et une icône file ouvrent le panneau de droite, un second clic le referme ; la page reste lisible à côté. La file d’attente est une **page** (`/file`) et les paroles s’ouvrent par le `⋯` puis une feuille ; la barre ne porte que `⋯`, file, plein écran, volume | Des icônes directes dans la barre : **paroles**, **file d’attente**, fiche du morceau. Chacune ouvre le panneau de droite (H1) et son icône dit si le panneau est ouvert (`aria-pressed`). Sur téléphone, les mêmes entrées ouvrent la feuille correspondante. La page `/file` reste pour la vue complète | M, dépend de H1 |
| H4 | Gestes associés | **Fait le 9 décembre 2026 (agent rapide, branche `lot/h4`), publié en 0.4.6.** Les trois gestes retenus par Aurélien existent : réordonner une playlist par la poignée (ligne qui suit le geste, les autres s’écartent, flèches haut et bas au clavier avec le focus qui suit, `PUT /api/playlists/<id>/order`), déposer un titre sur une playlist de la barre latérale (la playlist survolée s’allume, l’ajout part, le toast le dit, le panneau qui la tient se met à jour), et glisser une carte d’album ou de playlist vers le panneau de droite pour l’y ouvrir ; sous 1 100 px le geste ne s’arme pas et la carte garde son clic. **Preuves** : `scripts/qa_flow_h4.js` au vrai glisser, 33 contrôles sur 33 en WebKit **rejoués par l’orchestrateur**, résultats relus côté serveur ; mutation de `actions.reorderPlaylist` rejouée par l’orchestrateur : 5 contrôles rouges (11 sur 16) ; 29 routes capturées sans débordement ni erreur JavaScript ; référence de géométrie sans écart en Chromium (l’écart WebKit de 12 px est celui de sa barre de défilement, instrument) ; suite 1 353 sur sa base, 1 375 après fusion. **Retirés au passage** : le mode « Réordonner » à boutons et le bouton d’en-tête, remplacés par la poignée ; l’iPhone n’a pas de poignée (sous 900 px) et garde le menu ⋯ | Les gestes survivants de H4 : réordonner une playlist par glisser, déposer un titre sur une playlist de la barre latérale, glisser une carte vers le panneau. Le glisser de plusieurs titres reste écarté | M |
| H4b | Le panneau de droite s’ouvre au glisser | **Fait le 10 décembre 2026 (Opus 5.5, branche `lot/accueil`), fusionné et publié en 0.4.17.** Sur Mac à partir de 1 100 px, une carte d’album, de playlist, de mix du jour, de mix personnel ou de titre glissée vers la droite ouvre le panneau, même fermé : quand le pointeur approche le bord droit, la place du panneau s’allume (« Déposer pour ouvrir ici ») ; lâchée là, la carte s’y ouvre, un titre avec ses paroles ; lâchée ailleurs, rien. Le clic droit sur une carte de mix propose « Ouvrir dans le panneau » comme sur un album ou une playlist, et le panneau sait tenir un mix. Preuve : `scripts/qa_flow_accueil.js`, glisser à la vraie souris en WebKit, 50 contrôles sur 50 ; trois mutations rouges (place jamais allumée : 6 contrôles ; allumée dès le départ : 1 ; liens de mix hors du panneau : 3). Le bouton qui ouvrirait le panneau sans glisser n’est pas fait (piste gardée par Aurélien s’il en faut un). Pas exercé dans l’app macOS elle-même | Pendant un glisser, quand le pointeur approche le bord droit de la fenêtre, un contour s’affiche à l’endroit du panneau fermé ; au lâcher, le panneau s’ouvre avec ce qui a été lâché. Mac seulement, comme H4 | M |
| H6 | Aucune page de statistiques pour l’utilisateur | **Fait le 9 décembre (Opus 5.5, lot `h6`), publié** : `#/bilan`, `#/mois` et `#/mois/AAAA-MM` ne sont plus routés (une ancienne adresse ouvre l’accueil), le lien « Ton mois » de « Reprendre » et le bouton « Ton année » de décembre dans la Bibliothèque sont retirés (les Réglages n’en avaient pas), plus aucun écran n’appelle `/api/stats`. `recap.js`, `month.js` et leur feuille sont sortis de `static/` vers `docs/wrapped/` (dormants pour D12, ni chargés ni servis) ; `melos/stats.py`, `GET /api/stats` et `POST /api/stats/playlist` restent. Preuves : `tests/test_no_listening_stats_ui.py` (4 tests) et le parcours `scripts/qa_flow_no_stats.js` à 402 × 874 et 1440 × 900 (anciennes adresses, accueil, playlists, Réglages, puis Réglages › Lecture › Historique au doigt, zéro erreur JavaScript, zéro appel à `/api/stats`) ; mutations : l’entrée `bilan` remise dans `router.js` fait échouer le parcours et 2 tests, le lien « Ton mois » remis à l’accueil et la ligne Historique retirée des Réglages font échouer le parcours. Référence de géométrie sans autre écart que `/mix/1`, déjà présent sur le commit de départ ; 44 captures sans débordement. Décision d’origine : **Aucune page de statistiques pour l’utilisateur.** Décidé par Aurélien le 9 décembre : « pour ce qui est de mon mois ou de mon année, on va supprimer tout ça, la partie disponible pour l’utilisateur ». Il ne veut ni bouton dans l’accueil, ni page dédiée : le calcul des chiffres reste côté serveur (`melos/stats.py`) pour un usage interne, mais rien ne s’affiche. La page **Historique d’écoute** reste, à sa place dans les Réglages | `#/mois` et `#/recap` quittent l’interface (routes, vues, liens de l’accueil et des Réglages), et leurs tests de contrat suivent ; le serveur garde ses routes de statistiques si un usage interne les demande, sinon elles partent aussi. Rien d’autre n’affiche de stats. **Le rendez-vous de décembre est voulu** : le calcul et la vue restent dans le dépôt sans être exposés, pour un bilan annuel qui n’apparaîtrait qu’en décembre ; ce rendez-vous n’est pas dans cette version et rien ne doit le suggérer dans l’interface | M |
| H7 | Les menus ⋯ s’ouvrent ancrés à leur bouton, pas en feuille | **Fait, retrouvé fait le 10 décembre 2026.** `sheets.js` pose les menus dans un `Popover` ancré (`place`, au-dessus ou en dessous selon la place) et un écouteur `contextmenu` global ouvre le même menu au clic droit. Vérifié dans le navigateur : clic droit sur une ligne de titre, menu ancré au clic (392 / 468 px), aucune feuille ; les entrées du ⋯ passent par le même composant. | Le menu s’ouvre collé à son bouton, et le clic droit ouvre le même | S |

### Décisions prises le 7 décembre, sorties de la relecture des données

Aurélien a suivi les recommandations, avec une réserve sur les albums homonymes (les éditions avec
bonus font varier le nombre de pistes, la règle doit le tolérer) et un refus sur l’archive des
playlists à règles, qu’il n’utilise pas. **Appliquées le 7 décembre** dans les lots `decisions-edit`
et `decisions-v7` (1 222 tests, publiées) : chaque règle a son test et sa mutation vérifiée par
l’orchestrateur. L’écran de V2 est fait le 8 décembre.

| # | Décision | Ce qu’elle engage |
|---|---|---|
| V2 | On garde la suppression du suivi de l’artiste absorbé par une fusion, **mais l’aperçu l’annonce** : le suivi et ses sorties du Radar disparaissent | `merge_preview` porte `followed` et le compte de sorties ; la feuille de fusion affiche la phrase : **fait le 8 décembre** (« « X » ne sera plus suivi : ses 3 sorties du Radar disparaissent. » sous le tableau ; « Suivi : passe à « Y » » quand rien ne se perd), exercé sur un serveur d’essai dans les deux cas |
| V3 | Corriger l’artiste d’un album ne réécrit que les titres qui portaient l’artiste de l’album | les invités et les compilations gardent leur crédit ; le contrat doit le dire |
| V6 | Un album homonyme ne se relie que si **les listes de titres sont compatibles** (l’une contenue dans l’autre) ou si les comptes diffèrent de 2 au plus | une édition deluxe qui ajoute des titres passe, « Greatest Hits » contre « Greatest Hits II » non |
| V7 | **Les corrections faites dans Melos gagnent** ; les tags du fichier ne remplissent que le vide, et un album désaimé n’est pas réaimé par un réimport | schéma 14 : `tracks.edited`, marquage dans l’édition, respect au réimport |
| V13 | Un artiste placé dans un mix personnalisé est épargné, comme un artiste suivi | `prune_orphans` ne l’efface plus en silence |
| V14 | **Aucune archive** avant la suppression des playlists à règles : Aurélien n’en a pas | rien à faire, la migration 9 reste telle quelle |

### Ce qui dépend de toi, pas du code

**Fait le 7 décembre** : Tailscale est installé sur le Mac et l’iPhone (deux appareils appairés), et
`tailscale serve` publie déjà Melos en HTTPS sur le tailnet vers `127.0.0.1:8642` — vérifié en
interrogeant `serve status` et `/api/health` à travers l’adresse Tailscale (200). Ce n’est donc plus une
installation à faire, c’est une vérification à faire depuis le téléphone.

**Reste à ta main** : la liste à jour est au point 6 de la rubrique suivante. S’y ajoute, seulement si
tu veux les playlists Spotify de plus de 100 titres, la création d’une application Spotify gratuite.

### Où on en est, et ce qui reste (7 décembre au soir)

Quatre vagues de serveur, de tests et de mesures sont réunies sur la branche locale
`roadmap/integration` (1 200 tests, rien de publié, `main` intacte). Presque tout ce qui reste est de
l’**interface**, et une part se vérifie seulement sur ton iPhone et ton Mac.

**1. En cours sur Opus, l’un après l’autre.**
- Le panneau de droite et la barre de lecture : H1, H5 et C-35, C-19, C-26, C-27 (proposition pour D3),
  C-06, C-20, C-31. Repris après la coupure de quota de 13 h 24, sur un arbre à jour.
- **La relecture critique du code qui touche aux données est faite** (7 décembre, agent Opus, non
  publiée) : 25 constats, **8 corrections prouvées par mutation**, 6 décisions ouvertes (§ « Décisions
  en attente »), 12 points fragiles notés. Détail dans `docs/verification.md`, section « Relecture des
  données du 7 décembre ». Elle a débordé de son périmètre sur `stats.py` et `playlists.py`, pour la même
  règle de pochette partout : assumé.

**2. Les écrans des fonctions déjà prêtes côté serveur** : le plus gros reste, à confier à Opus.
Relier un fichier déplacé (A6), relancer un travail interrompu (A7, fait le 8 décembre), réparer le serveur permanent (A9),
l’interrupteur du volume nivelé (A10), corriger un album (A12), fusionner deux artistes (C1), choisir
une pochette (C4), filtrer la bibliothèque par artiste et y mener depuis la fiche (C5, C6, C-36),
l’image d’une playlist et la mosaïque d’un mix (C-29, C-30), le mois (D2), les découvertes (D3), la
recherche par paroles (D4), un seul bouton d’import (J1, J4), une mention de la file commune (A13).

**3. Les corrections d’écran du carnet**, après le panneau : l’historique de recherche (C-03, fait le 8 décembre), des
playlists à l’accueil (C-07), les réglages en sections (C-21, qui règle aussi C-23, C-24, C-32i et
C-32j), les sous-textes restants (C-18), la file éditable (D1), le glisser-déposer d’un dossier (C2),
puis les gestes qui dépendent du panneau (H2, H3 et ce qui en découle dans H4, faits le 8 décembre). Le filtre de discographie (C-10, C-37) reste
optionnel. **Trois contrastes ont été tranchés par Aurélien le 8 décembre 2026 (G1) : on ne change
rien**, les trois restent déclarés bas dans `KNOWN_LOW`, écart jugé non gênant ; le test continue de
mesurer sans rouvrir la question.

**4. Le hors ligne sur l’iPhone** (I1 à I7) : **fait le 8 décembre, publié** (branche `lot/offline`,
§13). Reste à le lire sur le vrai iPhone : la place accordée et la lecture écran verrouillé d’un titre gardé (R7).

**5. Les vérifications qui se font sans toi**, une fois l’interface stabilisée : les parcours scriptés
(R2), les 30 routes sans débordement (R5), le balayage des textes affichés (R6), la QA visuelle de
référence (G2), la première peinture et la frappe (P3, P4), l’espace disque (P8), la coupure réseau et
le réveil du Mac mesurés (A1, A4). Le débit de téléchargement (P2) demande de vrais téléchargements
depuis le Mac. Les styles en ligne (G4) n’ont pas de gain visible : à faire en dernier, ou pas.

**6. Ce qui ne se fait qu’avec toi.**
- Publier : réunir `roadmap/integration` dans `main`, puis une version. Sur ta demande seulement.
- Une chose sur l’iPhone, et une seule : la place que la musique gardée peut occuper. Ce qui était
  listé ici (écran verrouillé, commandes, écran d’accueil, ouverture sans le Mac) a été constaté par
  Aurélien le 8 décembre et marche. Tailscale doit rester connecté sur le Mac pendant les essais : il
  le coupe pour jouer sur GeForce Now, et une ouverture par `ts.net` échoue alors pour cette seule
  raison.
- L’installation d’une version et sa mise à jour depuis Réglages › Version (R8). La notification de
  fin de téléchargement (E2) ne s’affiche qu’une fois l’application installée dans `/Applications`.
- Rien pour l’avertissement de macOS : pas de compte Apple développeur payant (D6, 8 décembre 2026), le
  clic droit › Ouvrir reste la règle et ne changera pas.
- La consommation pendant une lecture (P6) : `powermetrics` demande le mot de passe administrateur.

---

## 10. Jalon correctif : les corrections relevées à l’usage

Ce jalon se remplit **une correction à la fois**, au fil des essais d’Aurélien. Chaque entrée reçoit un
numéro (`C-xx`), un écran, ce qu’on voit, ce qu’on veut, et sa taille. Une correction faite passe en
« fait » avec sa version. Rien n’entre ici sans une observation réelle : c’est un carnet de défauts
constatés, pas une liste d’envies.

### Refonte mobile, confiée à Opus 5.5 (captures d’un iPhone 17, 7 décembre au soir)

Aurélien a relevé ces défauts sur son téléphone, en PWA, sur la 0.4.1. Ce lot se confie **entier à Opus
5.5**, d’un bloc : la composition se juge sur l’ensemble d’un écran, pas correctif par correctif. La
taille de référence est celle d’un **iPhone 17** (402 × 874 points), pas XL, ni Pro, ni Max. Chaque
écran se vérifie en capture avant et après, à cette taille, et sur les autres largeurs courantes.

| # | Écran | Ce qu’on voit | Ce qu’on veut | Taille |
|---|---|---|---|---|
| M-01 | Lecture en cours | **Fait le 7 décembre (Opus 5.5), publié** : une rangée de cinq commandes, le bouton de lecture au milieu : son centre tombe sur celui de la pochette (écart mesuré 0 à 402 et à 390, contre -28,2 px avant) ; le minuteur descend dans la rangée d’actions, les paroles à gauche. Plus d’icône seule sur sa ligne. L’icône Paroles se retrouve seule sur sa ligne, sous le bouton play : la colonne est décalée et le play n’est plus dans l’axe du titre ni de la pochette | Une seule rangée d’actions sous les commandes, aucune icône orpheline, tout sur un axe | M |
| M-02 | Lecture en cours | **Fait le 7 décembre (Opus 5.5), publié** : les options quittent le coin de l’en-tête pour la droite du titre, à côté du cœur. Les trois points sont en haut à droite, loin du morceau | Les rapprocher du titre, à sa droite, ou les descendre dans la rangée des commandes ; la composition est à trancher par Opus | S |
| M-03 | Lecture en cours, en-tête | **Fait le 7 décembre (Opus 5.5), publié** : l’en-tête ne garde que le nom de la source ; « Depuis », la pastille et le logo ont disparu. « Depuis », une pastille et le nom, avec un dégradé qui rend le texte flou | Garder le seul nom de la source (playlist, album, mix), sans « Depuis », sans pastille ni logo ; rien quand il n’y a pas de source | S |
| M-04 | Lecture en cours, fond | **Fait le 7 décembre (Opus 5.5), publié** : le fond est un seul dégradé tiré de la pochette (teinte assombrie pour garder le texte secondaire à 5:1), sans calque ni cassure. Dégradé marron derrière la pochette, cassure nette vers le noir, flou en haut | Un fond continu tiré de la pochette, sans cassure ni flou | S |
| M-05 | Page album | **Fait le 7 décembre (Opus 5.5), publié** : en-tête d’album repris sur un axe, pochette, titre et artiste centrés, trois commandes groupées (aléatoire, lecture, menu). Composition décalée : rien n’est centré, les lignes partent de travers | En-tête repris : pochette, titre et artiste sur un axe, boutons groupés | M |
| M-06 | Page album | **Fait le 7 décembre (Opus 5.5), publié** : le cœur est passé sur la pochette, à son coin supérieur droit. **Écart assumé** : le bouton de lecture n’est pas seul, l’aléatoire l’accompagne à sa gauche et le menu à sa droite ; le lot a jugé « play seul » ambigu et a préféré l’alignement Apple Music. Tranché par Aurélien le 7 décembre : on garde ce que l’agent a décidé. Le cœur et le play vivent dans une rangée de boutons sous l’en-tête | Le cœur sur la pochette, comme sur la fiche artiste ; le play seul à côté du titre | S |
| M-07 | Page album | **Fait sur iPhone le 7 décembre (Opus 5.5), publié** : la mention « N titres en téléchargement » a quitté l’en-tête mobile. **Le Mac la garde** (hors périmètre du lot) : à reprendre. « 7 titres en téléchargement » occupe l’en-tête | Retirer : les titres se voient déjà arriver dans la liste | S |
| M-08 | Page album | **Fait le 7 décembre (Opus 5.5), publié** : année, nombre de titres et minutes sont descendus en pied de tracklist. Année, nombre de titres et minutes dans l’en-tête | Les descendre en pied de tracklist | S |
| M-09 | Bibliothèque | **Fait le 7 décembre (Opus 5.5), publié** : le bouton « Ton année » a quitté la barre ; il ne revenait qu’en décembre, seule porte vers `/bilan`. **Retiré le 9 décembre par H6** : le bouton n’existe plus, même en décembre. Un bouton « Ton année » | Supprimer : le récap n’existe qu’en décembre | S |
| M-10 | Bibliothèque, playlists | **Fait le 7 décembre (Opus 5.5), publié** : sur iPhone, la section ne porte plus de boutons : créer, mixer et importer passent par un « + » à droite des onglets, qui ouvre le menu existant. Le Mac garde ses deux boutons. Deux lignes « Nouvelle playlist » et « Importer de Spotify », mal centrées | Un seul « + » dans la barre du haut, qui ouvre les deux choix ; revoir cette barre (réglages, import d’un dossier) | M |
| M-11 | Fiche artiste | **Fait le 7 décembre (Opus 5.5), publié** : en-tête d’artiste recomposé et centré. Photo, titre non centré, rangée de boutons mal agencée | Recomposer l’en-tête | M |
| M-12 | Fiche artiste | **Fait le 7 décembre (Opus 5.5), publié** : la ligne des titres dit le like avec le cœur et mène à la liste. « 8 titres dans ta bibliothèque » dans un encadré carré | Dire « 8 titres likés » avec le cœur comme repère visuel, et rendre la ligne cliquable vers cette liste | S |
| M-13 | Playlist | **Fait sur iPhone le 7 décembre (Opus 5.5), publié** : le rectangle « PLAYLIST » a disparu de l’en-tête mobile. **Le Mac l’affiche toujours** (même collision de classe, hors périmètre) : à reprendre. Un grand rectangle portant « PLAYLIST » sous la pochette | Supprimer | S |
| M-14 | Playlist | **Fait le 7 décembre (Opus 5.5), publié** : le motif de rayures ne revient plus qu’une fois par écran. Les rayures reviennent plusieurs fois sur un même écran (sous le titre, au-dessus de « playlist vide ») | Une occurrence au plus par écran : le motif reste un accent, pas un fond | S |
| M-15 | Playlist vide | **Fait le 7 décembre (Opus 5.5), publié** : les boutons de la playlist tiennent sur une ligne : une action principale, le reste derrière le menu. Les boutons posés en vrac sur une ligne | Recomposer : une action principale, le reste derrière un menu | S |
| M-16 | Toutes les pages mobiles | **Fait le 7 décembre (Opus 5.5, dans la session), publié** : 28 routes capturées et mesurées à 402 × 874 avec un morceau en cours. Quatre défauts confirmés par la mesure, corrigés : une carte au nom long sortait de la grille (colonne `auto` de `.tile`, 570 px de contenu pour 370, cartes à 419 px de haut au lieu de 219 ; touchait aussi l’accueil et le Mac) ; mix et radar reprennent l’axe unique des albums et playlists (texte du titre à 201 sur 201, 138 sans la règle) ; le titre de la file d’attente tient sur une ligne (icône à la place du libellé) ; la ligne d’archive de la Sauvegarde passe ses boutons dessous. Écartés après vérification : cibles tactiles (déjà 44 × 44 par zone invisible), pochette du mini-lecteur (centrée, mesure prise pendant l’animation), durée et ⋯ des lignes (centrés). `qa_capture.js` et `qa_reference.js` sont à 402 × 874, la référence est régénérée ; le Mac à 1440 n’a pas bougé (15 écarts, tous à 390). Mise en page pensée pour un Mac, réduite tant bien que mal ; les captures de QA se font à 390 × 844 (iPhone 14/15) | Reprendre le responsive à la taille d’un iPhone 17, en PWA, écran par écran, et passer `scripts/qa_capture.js` à 402 × 874 pour la référence mobile | L |
| M-17 | Lecture en cours | **Fait le 7 décembre (Opus 5.5), publié** : cinq actions sous les commandes, chacune sur l’axe de la sienne (paroles, file d’attente, cœur sous le bouton de lecture, options, minuteur) ; titre, artiste et album centrés sur toute la largeur, sans icône à leur droite ; le volume, absent sur iPhone, prend sa propre ligne sur une fenêtre d’ordinateur étroite. Après la recomposition, la rangée d’actions ne porte que deux icônes, paroles et minuteur, aux deux bords, avec un vide au milieu ; et les options du morceau, à droite du titre, empêchent de centrer le titre | Remplir la rangée : **cinq actions régulièrement réparties** (paroles, file d’attente, cœur, options, minuteur), et **centrer le titre, l’artiste et l’album sur toute la largeur**, sans icône à leur droite. La variante d’Aurélien (cœur et file d’attente de part et d’autre du bouton de lecture, options dessous) est écartée : un bouton sous le play se lit comme une seconde commande de lecture. À juger sur captures | M |

### La règle d’ensemble : deux effets, pas trois

Décidée le 7 décembre en même temps que ces corrections, elle s’applique partout et prime sur le reste.

- **Écouter** (un appui sur la ligne, sur le triangle) : le titre ou l’album se télécharge et se joue.
  Sans like.
- **Aimer** (le cœur) : le titre ou l’album se télécharge et entre dans la bibliothèque, sans se jouer.
- **L’icône de téléchargement disparaît** de tout le langage visuel : plus de flèche sur les lignes,
  plus de bouton « télécharger » à côté d’un nom d’album. L’écran Téléchargements reste, pour suivre
  ce qui arrive.
- Aucun texte qui explique le mécanisme : l’interface montre l’action, elle ne la documente pas.

### Les corrections

| # | Écran | Ce qu’on voit | Ce qu’on veut | Taille |
|---|---|---|---|---|
| C-03 | Recherche | **Fait le 8 décembre (Opus 5.5, jalon programmé), publié** : avant toute saisie, la page Recherche montre « Récents » : les artistes ouverts depuis la recherche ou écoutés, en ronds (la rangée du catalogue), puis les dix dernières requêtes, chacune avec une horloge et une croix qui la retire. Un rond ouvre la fiche, une requête se relance d’un appui ; dès qu’on tape, la section disparaît et les résultats prennent sa place. L’historique vit sur le Mac (clé `search_history` de la table `settings`, aucun schéma nouveau) : une recherche tapée sur l’iPhone se retrouve sur le Mac, comme la file. Une requête n’entre que validée, suivie d’un appui sur un résultat, ou quand on quitte la page après la réponse du catalogue : la frappe seule n’écrit rien. Preuves : parcours au doigt à 402 × 874 (huit contrôles, zéro erreur JavaScript), 15 tests, mutations sur les deux bornes, le retrait, le refus du vide et le verrou d’écriture ; le parcours a trouvé une requête perdue quand le même appui retenait aussi l’artiste (deux écritures qui s’écrasaient), corrigée. Limite : un artiste ne se retire pas de la rangée, seules les requêtes ont leur croix. Aucun historique : chaque recherche repart de zéro | Les artistes récents en cercles, puis les dernières requêtes, d’un appui | M |
| C-06 | Téléphone et Mac | **Fait le 7 décembre, publié** : barre du bas à quatre onglets avec « Créer » (98 px chacun, iPhone et Mac), et le `+` de la barre latérale ouvre le même menu : nouvelle playlist, nouveau mix, import. Créer une playlist demande de passer par la Bibliothèque ; rien d’accessible d’un geste | Un « + » dans la barre du bas (mix, playlist, playlist à règles) ; même entrée dans la barre latérale du Mac | M |
| C-44 | Recherche | **Fait le 7 décembre, publié** : titre, champ et colonne partagent le même axe (centres mesurés 844 / 844 / 844 à 1440, 988 à 1728, 1072 à 1920) ; le champ garde ses 560 px et la page ne bouge qu’à cet endroit (un seul écart sur 40 mesures, `/recherche` à 1440). Le titre « Recherche » est aligné à gauche d’un champ de recherche large, si bien que leurs centres ne coïncident pas : mesuré à 1440, le champ est centré à 716 px sur 720, le titre à 543. Ça se lit comme un bloc mal centré | Mettre le titre et le champ sur le même axe : le titre centré au-dessus du champ, l’ensemble centré sur la zone de contenu | S |
| C-10 | Fiche artiste | **Fait le 8 décembre (Opus 5.5, dans la session), publié** : au-dessus de la discographie, des puces « Tout / Albums / Singles / EP / Compilations » (seulement les types présents, et seulement s’il y en a plusieurs) et un tri « Récents / Anciens » qui se garde quand on change de filtre ; sur iPhone les puces défilent sur une ligne, le tri reste visible à droite. Exercé sur une vraie discographie de 173 sorties (Moby) aux deux tailles : 76 singles filtrés, ordre inversé, aucun débordement ; ligne d’outils alignée sur la grille au pixel (280 et 1 408 à 1440). Mutations : tri, filtre. Sur une grande discographie, impossible de séparer albums, singles, EP ni de trier par date | Un filtre albums / singles / EP et un tri par date | M |
| C-18 | Toutes les pages | **Fait le 7 décembre, publié** : les cinq passages sont retirés (fiche artiste, mix du jour, état vide de la Bibliothèque, sous-texte du CSV, paragraphe de tête de la Sauvegarde, dont seule reste la conséquence sur les fichiers audio). `tests/test_settings_texts.py` interdit désormais les cinq chaînes au lieu de les attendre. Deux chaînes nouvelles, relues : « Mix du jour » et « Les fichiers audio n’y entrent pas : ils restent dans le dossier musique. » La fiche artiste perd au passage la date de dernière sortie connue, qui vivait dans la phrase supprimée. L’inventaire C-32 est fait sauf les réglages. Restent, relevés le 7 décembre après la passe : « Ses nouvelles sorties arrivent dans Radar… » (fiche artiste), « renouvelé chaque matin » (mix du jour), le texte de l’état vide de la Bibliothèque, l’explication du CSV (import Spotify), et le paragraphe de tête de la vue Sauvegarde (« Une sauvegarde copie la base… »), dont seule la conséquence « les fichiers audio n’y entrent pas » mérite de rester | Les supprimer ; garder ce qui oriente, pas ce qui documente ; revoir le style de ceux qui restent | M |

| C-19 | Mac, menu d’un titre | **Fait le 7 décembre, publié** : « Paroles » ouvre le panneau de droite, la page reste lisible ; la feuille centrée a disparu. « Paroles » ouvre une feuille centrée et masque la page | Le panneau de droite (H1) : les paroles s’ouvrent à côté, la page reste lisible | M |
| C-20 | Barre latérale du Mac | **Fait le 7 décembre, publié** : 0 entrée « Importer de Spotify » dans la barre latérale ; l’import vit dans le menu Créer. « Importer de Spotify » occupe une entrée permanente | L’entrée disparaît ; l’import n’est proposé que là où l’on crée une playlist | S |
| C-21 | Réglages | **Fait le 7 décembre (0.4.1)** : les réglages sont une page d’entrée et cinq pages (Musique, Lecture, Réseau et appareils, Application, Avancé), aucune ne dépasse un écran ; vérifié par l’orchestrateur (cinq pages chargées à 1440, aucun débordement, aucune erreur JS). Une seule page longue, tout mélangé | Des sections : musique, lecture, réseau et appareils, application, avancé. Chacune a sa page, on y entre et on revient | M |
| C-23 | Réglages et page Radar | **Fait le 7 décembre (0.4.1)** : le texte vient de `follows.apply_retention`, lu dans le code. « Au-delà, un titre du radar que tu n’as pas liké est supprimé » | Faux : la règle vaut pour **tout titre écouté sans like**, pas seulement le radar. Corriger les deux textes (réglages et en-tête du Radar) | S |
| C-24 | Réglages | **Fait le 7 décembre (0.4.1)** : les blocs sans réglage ont disparu (Mot de passe, fermer la fenêtre, Données). Des blocs qui ressemblent à des options mais ne se règlent pas : « Mot de passe », « Fermer la fenêtre garde Melos actif » | Ce qui ne se règle pas n’est pas une option : soit une phrase dans la section qui l’explique, soit supprimé | S |
| C-35 | Barre de lecture, icônes | **Fait le 7 décembre, publié** : l’icône paroles est dans la barre, à côté de la file ; le `⋯` garde les options du morceau. Il faut passer par le `⋯` puis « Paroles », ou quitter la page pour la file d’attente | Une icône **paroles** dans la barre, à côté de la file : un clic ouvre le panneau de droite, un second le referme. Le `⋯` garde les options du morceau (ajouter, aimer, corriger) | M, avec C-19 et H1 |
| C-36 | Fiche artiste | **Fait le 7 décembre, publié** : la carte compte les titres et n’apparaît pas quand il n’y en a aucun ; les autres compteurs de la fiche ouvrent déjà leur album. Les titres aimés de l’artiste existent dans une section, mais aucun renvoi ne mène à la bibliothèque réduite à lui | Une carte en haut de la fiche (« N titres dans ta bibliothèque »), qui ouvre la bibliothèque filtrée : un renvoi interne, pas un texte | S, avec C5 |
| C-39 | Application macOS, fermeture (`desktop/MelosApp.swift`, `melos/service.py`) | **Fait le 7 décembre, publié** : la coque dispatche SIGTERM, SIGINT et SIGHUP vers l’arrêt de l’enfant (SIGTERM puis SIGKILL après 3 s, hors du fil principal), pose `MELOS_PARENT_PID` au lancement, et le serveur relit ce pid toutes les 2 s pour sortir seul quand la coque a disparu ; sans la variable (launchd, ligne de commande) rien n’est surveillé. Cinq tests dans `tests/test_parent_watch.py`, dont un vrai serveur sous-processus qui sort en moins de 10 s et le même serveur qui reste vivant sans la variable ; mutation vérifiée par moi sur `parent_alive` (2 tests rouges, fichier restauré à l’octet). Le Swift compile avec la commande de `desktop/build.sh`, mais le chemin de signal n’est pas exercé à l’exécution. **Constaté le 7 décembre** : un `SIGTERM` sur la coque laisse le serveur Python enfant vivant, il écoutait encore 4 s après (relève du lot `installation`, 0.4.0) | Fermer l’application ferme son serveur : plus de processus orphelin qui garde le port 8642 sans fenêtre | S |
| C-25 | Application macOS | **Fait le 7 décembre, publié** : la coque lit `GET /api/update` (contrôle forcé seulement si le dernier a plus de six heures), annonce une version nouvelle une seule fois et renvoie à Réglages › Version, l’installation restant un clic ; annonce vue au journal avec un `update.json` de QA à 9.9.9. Une notification discrète quand une mise à jour est prête, jamais installée seule | Une notification discrète quand une mise à jour est prête, jamais installée seule | S |
| C-54 | Écran verrouillé, iPhone, AirPods | **Constaté par Aurélien le 17 décembre 2026** : en pause après le retrait des AirPods, le bouton lecture des AirPods (ou une commande de casque du même genre) lance **Apple Music**, un morceau au hasard ou une radio, jamais Melos. Le bouton lecture de l’écran verrouillé, touché à la main, reprend Melos ; le lecteur ouvert dans l’app aussi. Le geste qui échoue ne passe pas par l’écran de l’app | Que le bouton lecture d’un casque reprenne le morceau en pause. Aucune API web ne déclare une PWA comme lecteur média par défaut d’iOS : deux leviers restent à essayer sur l’appareil (paragraphe ci-dessous), et si aucun ne marche, la limite s’inscrit dans `docs/ETAT.md` | S |

**C-54, la piste avant d’écrire du code.** Retirer un casque est une interruption système : iOS met
l’audio en pause, et la session « lecture en cours » que tenait la PWA peut repartir au système. Le
bouton d’un casque ne parle pas à une application, il parle au système, qui reprend l’app média par
défaut quand plus personne ne tient la session. Deux choses que Melos ne fait pas encore peuvent
peser sur ce choix. Poser `navigator.audioSession` sur le type `playback` (Safari 16.4 et suivants) dit à iOS
que la page est un lecteur de musique ; des développeurs rapportent une reprise depuis l’écran
verrouillé d’une PWA redevenue fiable après l’avoir posé. Ré-enregistrer les actions de la Media
Session dans l’événement `playing` : iOS ignore, dit-on, celles posées avant que l’élément audio ne
devienne le lecteur courant, et Melos les pose une fois, au chargement du module (`player.js`). Le
premier tri est un relevé sur l’appareil d’Aurélien : noter côté serveur chaque action `play` reçue
de la session, puis refaire le geste avec les AirPods. Si l’action n’arrive jamais, la page n’a plus
la main et seule la session se défend ; si elle arrive et que `audio.play()` est refusé, c’est un
autre correctif.

Ordre proposé : **C-12 avec C-11 et C-13** (un seul chantier, la règle des deux effets), puis les
corrections d’une ligne (C-04, C-05, C-16, C-17, C-09, C-01, C-02), puis C-06 et C-07, puis C-03,
C-10, C-14, C-15, C-20 à C-24 (réglages et libellés), C-19 et C-35 (le panneau et ses entrées dans la barre), C-25 à C-27, C-31 (l’ajout de titres rendu évident), C-28 à C-30
(pochettes, puis retrait des playlists à règles, qui touche les données), et C-18 en dernier parce
qu’il touche toutes les pages. H1 ouvre le chantier des deux panneaux, dont dépendent C-19, H2, H3 et H4.

### Corrections de la barre de lecture (Mac), 7 décembre

| # | Écran | Ce qu’on voit | Ce qu’on veut | Taille |
|---|---|---|---|---|
| C-26 | Barre de lecture, Mac | **Fait le 7 décembre, publié** : le `⋯` a rejoint le morceau, à 40 px du cœur (x = 393 contre 353 à 1440). Le `⋯` « Options du morceau » est posé juste après le libellé de contexte, à côté du bouton de file : il semble concerner la file, pas le morceau | Le `⋯` rejoint le morceau, dans le bloc de gauche, à côté du cœur : c’est bien le morceau qu’il concerne | S |
| C-27 | Barre de lecture, Mac | **Fait le 7 décembre, publié** : plus de libellé de contexte dans la barre ; l’album, l’artiste et leurs liens sont dans le bloc de gauche (D3 validée). Un libellé de contexte (« bandeau Melos » + nom, par exemple « A7 » ou « Écoutés récemment ») sans pochette, alors que la pochette est déjà à gauche avec le titre | Le bloc de gauche porte l’album (pochette, titre, artiste, album), et le libellé de contexte disparaît ou devient une mention discrète sans bandeau : deux fois la même information, dont une sans image, ne se justifie pas | S |
| C-46 | Mini-lecteur, iPhone | **Fait le 9 décembre 2026 (worker DeepSeek, lot `lecteur`), vérifié par l’orchestrateur, publié en 0.4.4.** La barre du mini-lecteur déclarait quatre colonnes pour cinq éléments depuis l’ajout du ⋯ : le bouton lecture tombait sur une seconde ligne implicite, les deux rangées se partageaient 60 px, et tout remontait de 10 px, ce qui coupait la pochette sous `overflow: hidden`. Une colonne de plus : une seule rangée de 60 px, centres à 0 px du centre de la barre, pochette entière. Parcours `scripts/qa_flow_mini_player.js` rejoué en WebKit à 402 × 718, 754 et 874 par l’orchestrateur : quatre contrôles vrais ; grille remise à quatre colonnes, quatre contrôles faux, fichier restauré à l’octet. Limite : les zones sûres du bas de l’écran valent zéro dans le navigateur, la place de la barre dans l’application installée n’est pas reproduite | La pochette entière, et tout le contenu de la barre centré verticalement. À mesurer en WebKit à 402 × 718 et 402 × 754 (barre de Safari déployée et repliée), et en PWA installée, où la zone du bas de l’écran change la hauteur utile | S |
| C-47 | Lecteur plein écran, iPhone | **Fait le 9 décembre 2026 (worker DeepSeek, lot `lecteur`), vérifié par l’orchestrateur, publié en 0.4.4.** Le titre du lecteur plein écran devient un lien vers son album quand il en a un (texte simple sinon) ; l’artiste et l’album gardent leurs liens ; la feuille se referme dans les trois cas (`goto`). La cible du titre fait 44,4 px de haut et 44 px réellement balayés, sans déplacer le texte ni changer sa couleur. Même parcours : titre remis en texte simple, le contrôle échoue, fichier restauré. Non couvert par le parcours : le cas d’un titre sans album, qui n’a pas de lien | Toucher le titre ou l’album ouvre la page de l’album, toucher l’artiste ouvre sa fiche, et le lecteur plein écran se referme. Les zones touchables font au moins 44 px de haut. Un titre sans album (catalogue) n’a pas de lien sur le titre | S |

### Playlists, mix et pochettes, 7 décembre

| # | Écran | Ce qu’on voit | Ce qu’on veut | Taille |
|---|---|---|---|---|
| C-29 | Fiche de playlist | **Fait le 8 décembre (Opus 5.5, dans la session), publié** : le ⋯ d’une playlist propose « Changer l’image… » (le sélecteur du système s’ouvre dans le geste) et « Revenir à la mosaïque » ; l’image suit sur la carte de la bibliothèque et de l’accueil, qui montrent désormais la même mosaïque que la page. Parcours au doigt rejoué à 402 × 874 (sélecteur ouvert, image posée, mosaïque rendue). **Serveur fait le 7 décembre, publié** : `POST`/`DELETE /api/playlists/<id>/image`, `playlists.image` (schéma 13), le plafond du cache des pochettes la protège de l’éviction. **Le choix de l’image est dans la fiche** (« Changer l’image… » au menu, champ fichier, `POST`) et a été exercé le 8 décembre : le reste était un reliquat | Pouvoir **choisir une image** pour illustrer la playlist, et la remplacer ; le bandeau reste le défaut | M |
| C-30 | Mix d’artistes | **Fait le 8 décembre (Opus 5.5, dans la session), publié** : un mix d’artistes a sa page (`#/mes-mix/<id>`) avec sa mosaïque de photos (une à quatre cases), l’en-tête d’un seul axe, et un ⋯ pour la file, renommer, changer l’image, revenir à la mosaïque, supprimer ; « Mes mix » à l’accueil devient une rangée de cartes ; un mix créé ouvre sa page. Avant, on ne pouvait ni ouvrir, ni renommer, ni supprimer un mix à l’écran. Mutation : sans la règle de la mosaïque à trois, la première photo retombe de 125 × 249 à 125 × 125 ; sans la règle d’en-tête, le play glisse de 201 à 149. **Serveur fait le 7 décembre, publié** : `custom_mixes.image` et `pictures` (jusqu’à quatre photos d’artistes) dans la forme d’un mix, routes d’image. **La mosaïque et le choix de l’image sont rendus** (`custom-mix.js`, `Artwork` une à quatre cases) : le reste contredisait le début de la ligne | Une **mosaïque des photos de profil** des artistes du mix comme pochette, et la possibilité de la remplacer par une image, mix comme playlist | M |
| C-31 | Ajout de titres à une playlist | **Fait le 7 décembre, publié** : le `+` de 44 px suit Lire dans la rangée d’actions (Mac 544 → 608, iPhone 110 → 174) ; l’état vide perd son bouton doublon. Le chemin existe et fonctionne (« Ajouter des titres » sous le titre, puis un `+` par ligne, mesuré à 34 px, sur Mac et iPhone), mais le bouton est un `btn-sm` discret sous la ligne d’informations : on ne le trouve pas | L’ajout devient une **action de l’en-tête** (à côté de Lire, un `+`), et le glisser-déposer de H2 fait le reste. Le mode ajout garde sa bande « Vers Route de nuit » | S |

Note : C-28 et C-29 touchent les données. Retirer les playlists à règles supprime une table et ses règles enregistrées ; l’opération se fait par migration (`user_version` 9) et se dit à l’écran, jamais en silence.

### Sous-textes et doublons de bouton, inventaire mesuré (7 décembre)

La règle, énoncée par Aurélien : **une application se comprend au geste**. Un titre de section est un
titre et une action, rien d’autre. Aucun paragraphe n’explique une fonction ; les seuls textes qui
restent disent une **conséquence** (« le fichier ne bouge pas ») ou **ce qu’il faut faire** dans un cas
précis (erreur, dossier introuvable), jamais comment l’app fonctionne.

L’inventaire ci-dessous vient d’un balayage des 22 fichiers de `static/js`, puis d’une lecture ligne à
ligne. 68 textes d’appoint existent ; 12 sont à retirer, 6 sont à garder et 50 sont des textes de
données (nom d’artiste, compteur, durée) qui n’ont rien à voir.

| # | Endroit | Texte ou doublon | Ce qu’on en fait |
|---|---|---|---|
| C-32i | Réglages, yt-dlp (`settings.js:90`) | **Fait le 7 décembre (0.4.1)** : yt-dlp se réduit à sa version et à un bouton « Mettre à jour ». « L’outil qui télécharge l’audio. YouTube change souvent… » | Réduit à une ligne d’état (version installée), sans explication |
| C-32j | Réglages, Spotify (`settings.js:108`) | **Fait le 7 décembre (0.4.1)** : le sous-texte a disparu avec le rangement du bloc Spotify dans Avancé. « Sans eux, le lien d’une playlist publique donne ses 100 premiers titres… » | Disparaît avec C-22 |

À garder, avec leur raison : `files.js:52` et `files.js:73` (ce que la liste contient, sinon on ne
comprend pas pourquoi ces fichiers sont là), `downloads.js:35` (« Plusieurs versions se ressemblent. Laquelle garder ? »
— une question posée à toi, pas une explication), `sheets.js:162` (le fichier ne bouge pas, au moment
de supprimer), et dans les réglages les phrases qui disent une **conséquence** (`lan_access`, mise à
jour quotidienne, Tailscale absent).

| # | Point de structure | Ce qu’on voit | Ce qu’on veut | Taille |
|---|---|---|---|---|

Vérification après correction : aucune section de l’accueil, de la recherche, du radar, des
téléchargements ni des réglages ne contient plus de paragraphe explicatif ; une capture de chaque page
en 390 et 1440 px, lue à l’œil, et le compte des textes d’appoint ramené de 68 à 56 environ, les 6
conservés étant nommés ci-dessus.

---

## 11. Performance : débit et coût sur le Mac

Deux questions distinctes, mesurées séparément : **combien de temps met une action** (débit), et
**combien coûte Melos quand il ne fait rien** (empreinte matérielle). La seconde compte autant que la
première : le serveur permanent tourne jour et nuit sur le Mac d’Aurélien, y compris sur batterie.

### État mesuré le 7 décembre, sur la vraie bibliothèque (56 titres, base de 232 Ko)

| Mesure | Valeur | Comment |
|---|---|---|
| Serveur au repos, processeur | **0,0 %** sur trois relevés espacés de 4 s | `ps -o %cpu=,rss= -p <pid>` |
| Serveur au repos, mémoire | **34 Mo** (34 176 à 34 192 Ko) | idem, `rss` |
| `/api/home` | 7,4 ms | `curl -w %{time_total}` |
| `/api/tracks?limit=100` | 3,3 ms | idem |
| `/api/albums`, `/api/artists`, `/api/radar` | 1,1 à 1,3 ms | idem |
| Interface servie | 404 Ko de JS, 80 Ko de CSS, 784 Ko au total | `du -sh static` |

Conclusion honnête : **à cette taille, rien n’est lent**. Ces chiffres ne disent donc rien de la
bibliothèque de 3 000 titres ni d’un iPhone en 4G. Le premier livrable de ce jalon n’est pas une
optimisation, c’est un **banc d’essai** : un générateur de bibliothèque synthétique qui écrit
directement en base (2 000, puis 5 000 titres, sans encoder d’audio), pour mesurer les mêmes routes
sans mentir.

### Les chantiers

| # | Chantier | Aujourd’hui | Comment on mesure | Cible | Taille |
|---|---|---|---|---|---|
| P1 | Banc d’essai | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : `scripts/qa_bench_library.py <data_dir> --tracks N` : 2 000 titres en 0,10 s, 5 000 en 0,26 s, déterministe à graine égale ; commandes et chiffres dans `docs/perf.md` | Un script qui insère N artistes, albums et titres en base, avec fichiers factices, en quelques secondes | Deux bibliothèques de test : 2 000 et 5 000 titres, reproductibles | S |
| P2 | Débit de téléchargement | **Mesuré le 7 décembre, publié** : `scripts/measure_perf.py` chronomètre la chaîne locale sur 100 morceaux ; **39,6 ms de médiane** (72,5 ms au pire), dont 35,6 ms pour ffmpeg seul. **avconvert coûte 2 182 ms par titre**, un coût fixe qui ne dépend pas du morceau : sans ffmpeg, 100 titres prennent 3 min 38 au lieu de 3,6 s. **Décision : pas de parallélisme**, le travail local n’est pas le goulot. Le réseau reste à mesurer. Un seul job à la fois, par choix ; le temps par titre n’a jamais été consigné | Chronomètre par étape (yt-dlp, conversion, écriture) sur 10 titres réels | Connaître le temps médian et le goulot ; décider si le parallélisme vaut la complexité | S |
| P3 | Bibliothèque à l’échelle | **Première peinture mesurée le 7 décembre, publiée** : `scripts/measure_first_paint.js` et `docs/perf-liste.md` ; en 390 × 844, médiane 104,5 ms à 2 000 titres et 124,2 ms à 5 000 (serveur compris : 10 à 18 ms, soit 10 à 15 % du délai), 189 à 194 ms avec un processeur ralenti ×4. Marge de cinq à huit fois sous la seconde ; la taille de la bibliothèque ne déplace presque rien. Limites dites : Chromium et non WebKit, boucle locale, bibliothèque sans pochettes. **Temps serveur mesuré le 7 décembre** (`docs/perf.md`) : première page de `/api/tracks` en 11 à 13 ms à 2 000 et 5 000 titres, dernière page en 15 à 27 ms (tri sur une clé non indexable), albums, artistes et accueil sous 6 ms. **La première peinture en 390 px est mesurée** (`scripts/measure_first_paint.js`, 390 × 844, 104,5 ms à 2 000 titres et 124,2 ms à 5 000, `docs/perf-liste.md`) : le reste était faux | Temps de `/api/tracks` et première peinture à 2 000 et 5 000 titres, en 390 px | Première peinture sous 1 s, défilement sans à-coup | M |
| P4 | Recherche | **Mesuré de bout en bout le 8 décembre** (`docs/perf.md` §8, 2 000 titres, frappe à 120 ms entre touches, iPhone et Mac) : aucune requête par touche (0 à 2 requêtes locales par saisie, une seule au catalogue) ; le résultat local s’affiche 280 à 340 ms après la dernière touche, mais il était déjà à l’écran avant la dernière touche dans 16 essais sur 20 ; le catalogue répond en 1,4 à 1,5 s de médiane sur le réseau (pire 3,5 s, temps du service distant). **Décision** : les attentes de 180 ms (locale) et 450 ms (catalogue) sont gardées ; descendre sous 100 ms demanderait une requête par touche, ce que la cible interdit. La cible « local sous 100 ms » est remplacée par « résultat local visible dès les premières lettres » | Frappe au clavier d’un titre connu, temps jusqu’à l’affichage, repos compris | Résultat local sous 100 ms, catalogue sous 1,5 s, aucune requête par frappe | S |
| P5 | Import d’un dossier | **Mesuré le 7 décembre** (`docs/perf.md` §5) : 500 fichiers en 0,28 s de médiane (1 790 fichiers/s), mémoire résidente de 34,0 à 39,4 Mo, `/api/tracks` répond en 2,6 à 13,9 ms pendant l’import, réimport en 0,105 s. Aucune correction appliquée : les trois goulots redoutés sont absents (pas de COUNT plein texte par fichier, pas de transaction par fichier, pochettes lues une fois). Le seul poste lourd est la double ouverture des métadonnées du même fichier (72 % du temps profilé, 0,15 s sur 0,44 s), chiffré dans `docs/perf.md` et non appliqué. Non mesurés : la phase catalogue (désactivée en `--offline`, probablement le vrai coût en production), 5 000 fichiers, et la feuille d’import à l’écran. Durée, mémoire, état de l’interface pendant l’import | Mesure du 7 décembre, méthode et journal dans `docs/perf.md` §5 | Import sans gel de l’interface, mémoire stable | M |
| P6 | Coût d’une lecture | Le serveur sert le fichier en flux, la pochette par `/api/image` | `powermetrics` pendant 30 min de lecture, puis au repos la nuit | Ne pas réveiller le Mac pour rien ; mesurer la part du serveur dans la consommation | S |
| P7 | Réveils du planificateur | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : 23 040 réveils par 24 h hors HTTP (planificateur 1 440, téléchargeur 17 280, surveillance de version 4 320), 0,03 % d’un cœur et 46 Mo au repos sur 120 s (`docs/perf.md`) : sous le seuil de 0,1 %, le réveil par minute reste | Nombre de réveils par 24 h, énergie associée | Un réveil par minute est acceptable s’il coûte moins de 0,1 % ; sinon, réveil à l’événement | S |
| P8 | Espace disque | **Alerte faite le 7 décembre, publiée** : `disk_usage` rend `low_space` (sous 5 × 10^9 octets, strict), la décision vit dans `low_disk_warning` testée à l’octet injecté (5,0 / 4,9 / 5,1 Go, zéro), Réglages › Musique affiche « 147 Go libres » et une ligne d’avertissement sous le seuil, sans jamais bloquer un téléchargement ; mutation du seuil vérifiée par moi (2 tests rouges, restauré). **Chiffres faits le 7 décembre, publiés** : 1 000 titres = 3,83 Go, 5 000 titres = 19,16 Go, soit 0,75 % et 3,74 % d’un disque de 512 Go (3,68 Mo par morceau, 110 Ko par pochette, 24 à 122 Mo d’archives). **L’alerte et le chiffre sont rendus** dans Réglages › Musique (`freeGo`, avertissement `low_space`) : le reste était faux. 3 à 4 Mo par titre, pochettes en plus, archives de sauvegarde gardées | Taille réelle de la bibliothèque, des pochettes, des archives | Un chiffre connu et affiché, une alerte quand le disque passe sous 5 Go | S |

### Ce qui n’est pas un chantier

Le nombre de requêtes d’une page est déjà raisonnable, le JS est vendorisé sans build et servi par le
même processus, et il n’y a ni base distante ni serveur à louer : il n’y a donc **rien à gagner** côté
infrastructure. Tout le gain possible est dans la bibliothèque à l’échelle et dans le coût de veille.

---

## 12. Revérification : prouver que ce qui est fait est bien fait

Les jalons 9 à 11 disent quoi construire. Celui-ci dit **comment on vérifie ce qui est déjà construit**,
parce qu’une fonction livrée sans preuve récente est une fonction dont on ne sait rien. Il se déclenche
avant une release importante (la 0.4) et après toute passe de design.

Rien ici n’est une impression : chaque point rend un **rapport daté**, avec la commande lancée, le
résultat obtenu et l’écart constaté. Un point sans preuve reste ouvert.

| # | Vérification | Ce qui est en jeu | Comment on prouve | Taille |
|---|---|---|---|---|
| R1 | Chaque route de l’API répond à son contrat | **Fait le 7 décembre, publié** : voir G3, les deux tests tiennent la promesse dans les deux sens. Formes JSON, codes d’erreur, pagination : `docs/contrat.md` peut avoir vieilli | Un test par route et par code d’erreur, et une comparaison mécanique du contrat avec le code | M |
| R2 | Chaque parcours de l’interface fonctionne | **Fait le 7 décembre, publié** : sept parcours scriptés et joués sur la bibliothèque fictive, `scripts/qa_flow_search.js`, `_like`, `_album_like`, `_playlist`, `_mix`, `_artist`, `_import_backup`, avec le tableau des preuves dans `docs/parcours.md`. Détail mesuré : recherche 6 → 4 → 1 lignes à la frappe, like 32 → 31 → 32, playlist de 2 titres jouée et sa file conforme, mix de 32 titres, suivi d’artiste qui survit au rechargement, second import de 4 fichiers compté « inchangé », archive de sauvegarde nommée. Hors de portée, écrit dans le document : téléchargement et paroles (réseau), catalogue distant, iPhone réel. **Constat au passage, sans défaut** : la vue « Aimés » n’est plus atteignable parce qu’elle a été retirée le 6 décembre (une seule notion, la bibliothèque) ; `LikedView` reste montée mais aucune route ne la sert, à supprimer un jour de ménage | Chaque parcours de l’interface fonctionne, sur la bibliothèque fictive et sur une copie de la vraie | M |
| R3 | Les tests protègent vraiment | **Fait le 7 décembre** : les trois règles restantes sont tenues par un test, chacune avec sa preuve de mutation (retirer la règle fait échouer le test) : la disponibilité d’un titre (constat d’absence de sept jours, deux mutations), le refus de toute écriture venue d’un autre site (retirer le contrôle laisse la page étrangère créer une playlist), l’interdiction de supprimer un fichier importé (deux mutations : tout autoriser, puis autoriser seulement le dossier musique). Voir `docs/verification.md`. Défaut vu au passage, non corrigé : la file de lecture ne consulte pas la disponibilité, seul l’affichage grise le titre. Casser volontairement chaque règle sensible (like d’album, rétention 30 jours, disponibilité, barrière réseau, refus d’écriture) et vérifier que le test échoue, puis restaurer | Casser volontairement chaque règle sensible (like d’album, rétention 30 jours, disponibilité, barrière réseau, refus d’écriture) et voir le test rougir | M |
| R4 | Les migrations ne perdent rien | **Fait le 7 décembre, publié** : une base de chaque schéma publié (1 à 8) et de la référence du 13, avec des lignes, migre sans perte ; chaque version migrée a la structure d’une base neuve (`tests/test_migrations.py`, 30 tests). Les références 5 à 8 ont été corrigées sur le code publié réel, et la base du Mac vérifiée en lecture seule. Détail et mutations dans `docs/verification.md` | Fabriquer une base de chaque version, migrer, comparer les lignes avant et après | M |
| R5 | L’interface ne déborde pas et ne crie pas | **Fait le 9 décembre 2026 (lot `r5`, Opus 5.5), publié.** 36 routes lues une à une en 402 × 874 et 1 440 × 900 (72 captures, bibliothèque fictive), chaque constat de l’outil de vision recontrôlé par une mesure DOM. Neuf défauts corrigés : le surtitre des en-têtes (G5) ; deux filets frères de la barre latérale de longueurs différentes ; « Radar · 0 titre » sous « Radar » ; 14 px entre titre et sous-titre sur « Sur cet iPhone » ; « Brume Électri… » dans les ronds d’artistes ; tous les boutons de 40 px sans cible de 44 px au doigt ; états vides du Radar et du mix d’artistes calés à gauche sous un en-tête centré ; « une de ces adresses » pour une seule ; un mot seul en fin de paragraphe. Le banc `qa_capture.js` montrait la recherche vide pour `/recherche?q=` : corrigé, 33 routes. Preuves : `tests/test_header_surtitle.py`, `tests/test_touch_targets.py` (une mutation chacun), 72 captures sans débordement ni erreur JS, référence de géométrie réenregistrée sans écart non expliqué. **À trancher** : G6 (trois directions), l’aplat du `+` d’une playlist sur Mac. Détail : `docs/design-pass.md` § « Lecture à l’œil des routes » | Les 30 routes en 390 et 1440 px, plus une lecture à l’œil des captures | fait |
| R6 | Les textes disent la vérité | Plus aucun nom de service, plus aucun sous-texte qui explique le mécanisme, plus aucune promesse fausse **Fait le 8 décembre** : audit des 26 routes et des chaînes du code (DeepSeek, vérifié ligne à ligne), sept textes corrigés : « YouTube » retiré des deux erreurs de téléchargement, les états vides de l’accueil, de l’Historique et des Téléchargements ne décrivent plus le mécanisme, la feuille d’import ne liste plus les formats, « L’interface ne supprime aucun fichier » (faux depuis la corbeille) retiré, « somme SHA-256 » devient « Vérification de la mise à jour… ». Les phrases retirées sont interdites par `tests/test_settings_texts.py` (deux mutations). Gardés exprès : le délai de conservation (il dit l’effet du réglage), le contenu d’une sauvegarde, les chargements « Le Mac … » (DESIGN), les étiquettes « Import Spotify ». Exportify dans les erreurs d’import : gardé (décision D5, §15) | Balayage des chaînes affichées (`document.body.innerText` sur chaque route), liste des écarts | S |
| R7 | L’iPhone réel | **Constaté par Aurélien le 8 décembre** : écran verrouillé et ses commandes, PWA sur l’écran d’accueil, ouverture sans le Mac par l’adresse du tailnet, tout fonctionne sur son téléphone depuis longtemps | Deux lectures neuves, qui viennent du lot hors ligne : la lecture écran verrouillé d’un titre qui vient du stockage du téléphone (enchaînement au titre suivant compris), et la place accordée, à lire dans Réglages › Sur cet iPhone, ligne « Place accordée » | reste : ces deux lectures, une fois le lot hors ligne installé |
| R8 | Les releases s’installent | **Prouvé le 7 décembre sur la 0.4.0** : sommes SHA-256 du DMG et du zip égales à `SHA256SUMS` **et** aux empreintes publiées par GitHub (trois sources), DMG monté et CRC vérifiés, app copiée par `ditto`, lancée sur 8659, `/api/health` 200 en 0.4.0, `/api/update` dit à jour (`latest v0.4.0`, `available false`), et `POST /api/update/install` refuse proprement. `codesign --verify --deep --strict` passe (signature ad hoc), `spctl` refuse et `syspolicy_check` réclame le ticket de notarisation : c’est E3. **Non prouvé** : le remplacement du bundle en place (aucune version plus récente à installer), le premier lancement avec quarantaine, un Mac Intel. Détail dans `docs/installation.md` | Une installation réelle depuis la page des releases, puis une mise à jour depuis la version précédente | S, à faire à la main |

Ce que ce jalon produit : un document `docs/verification.md` daté, une ligne par point avec **fait**,
**écart** ou **non fait**, et pour chaque écart un renvoi vers le carnet corrigé (`C-xx`). C’est ce
document qu’on lit avant de dire qu’une version est stable, pas le nombre de tests verts.

---

## 13. Hors ligne sur l’iPhone : ce que ça veut dire, et ce qu’on peut faire

**Le constat.** La musique n’est jamais sur le téléphone. L’iPhone joue une adresse servie par le Mac
(`/api/stream/<id>`, avec Range), et le service worker n’a jamais le droit de mettre en cache `/api/`
ni `/media/` (c’est écrit dans `static/sw.js`). Donc : Mac injoignable, ou téléphone sans réseau, et le
morceau s’arrête au bout des quelques secondes déjà en mémoire. Les fichiers sont bien locaux, mais
**locaux sur le Mac**, pas sur l’iPhone.

**Conséquence pour le train.** Mac fermé, c’est une mise en veille : le serveur n’existe plus, même si
le téléphone a de la 4G. Le tailnet tombe avec le Mac. Il n’y a donc pas de réglage magique côté réseau :
la seule réponse fiable est **d’avoir la musique sur le téléphone avant de partir**.

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| I1 | Le morceau en cours survit aux coupures | Quelques secondes de tampon seulement : un tunnel coupe la lecture | **Fait le 8 décembre, publié** (branche `lot/offline`) : un titre qui n’est pas gardé descend en entier pendant qu’il joue (une seule descente, qui nourrit aussi le lecteur) dans une réserve des trois derniers morceaux ; dès qu’il y est, l’appareil le sert. Preuve : titre de 150 s copié en 10,6 s, réseau coupé 30 s, lecture de 14,4 à 44,5 s sans arrêt ; flux rechargé pendant la coupure, joué depuis l’appareil ; plage en 206. Limite : un titre sauté avant la fin de sa descente n’est pas gardé | S |
| I2 | Garder de la musique sur le téléphone | Rien n’est stocké sur l’iPhone | **Fait le 8 décembre, publié** : « Mettre sur l’iPhone » dans le ⋯ d’un album, d’une playlist, d’un mix du jour et d’un mix d’artistes, et dans le menu d’un titre (il rejoint « Titres choisis ») ; toute la bibliothèque depuis l’écran « Sur cet iPhone », nombre de titres et taille annoncés avant de confirmer. L’audio et les pochettes vont dans le stockage du site (Cache API, servi par le service worker sous l’adresse habituelle du titre), les fiches dans IndexedDB. Un titre dont le fichier manque sur le Mac ne part pas, et l’en-tête le dit (« 3/4 »). `navigator.storage.persist()` est demandé, sans promesse à l’écran : Chromium a répondu `false`. Réservé à l’iPhone, l’iPad et Android ; ni l’app macOS ni un navigateur de bureau | L |
| I3 | Le petit catalogue local | Sans le Mac, l’interface s’ouvre mais ne sait rien : les pages se remplissent par l’API | **Fait le 8 décembre, publié** : sans le Mac, la Bibliothèque (titres, albums, artistes, playlists), l’album, la playlist et les mix se lisent sur l’appareil ; un titre non gardé est grisé, sans texte ; une page qui n’y est pas dit « Pas sur l’iPhone » ; l’accueil montre ce qui est sur l’iPhone et le bandeau dit que cette musique se joue. La lecture saute les titres absents. Preuve : serveur arrêté et réseau coupé, l’app se recharge, l’album s’ouvre, joue, cherche à 15 s, enchaîne ; Mac présent, un titre gardé se joue sans une requête audio au Mac (relais qui compte les requêtes). Limite : la page d’un artiste et la recherche attendent le Mac | M |
| I4 | L’écran « Sur cet iPhone » | Aucun endroit ne dit ce qui est sur le téléphone ni la place que ça prend | **Fait le 8 décembre, publié** : depuis Réglages et l’en-tête de la Bibliothèque ; le nombre de titres et la place prise, comptée dans les réserves elles-mêmes ; la **place accordée** par le système (quota du navigateur, « Place accordée : … ») ; chaque collection avec sa taille et sa corbeille, « Toute la bibliothèque », « Tout effacer ». Preuve : effacer la bibliothèque fait passer la place de 14,2 à 1,7 Mo, tout effacer à 0, et le témoin du Mac s’efface. `storage.estimate().usage` n’est pas utilisé : il ne redescend pas après un effacement (−8 Ko pour 1,66 Mo rendus) | M |
| I5 | La file de transfert | Rien | **Fait le 8 décembre, publié** : un titre à la fois, « Transfert · 3 sur 18 », une barre qui avance, Pause et Reprendre ; un fichier n’entre que s’il a la taille annoncée par le Mac et par la réponse ; après une rupture la file repart seule au bout de 5 s, au retour au premier plan, ou au relancement de l’app. Preuve (relais bridé à 300 Ko/s, lot de 18 titres) : barre de 11,4 à 13,6 % en 1,2 s ; pause sans rien qui descende ; rechargement en plein transfert sans fichier partiel ; un flux arrêté net à mi-chemin et un flux rompu sont redemandés puis gardés entiers à l’octet ; un fichier changé sur le Mac est refusé après trois essais. Mutations : sans la garde, la moitié d’un titre entre ; sans la relance, la file reste bloquée. Limites : un titre interrompu repart de son début ; iOS suspend une app en arrière-plan, le transfert attend donc son retour au premier plan | M |
| I6 | Le mode train, écrit | Rien n’est dit à l’écran | **Retiré le 8 décembre 2026 par D7** : la section « Sans réseau » a existé quelques heures (deux phrases sur ce qui se joue sans réseau et sur le Mac qui dort) puis a disparu ; l’écran « Sur cet iPhone » ne porte plus aucun texte de consigne, et c’est le transfert arrêté qui parle (D7, §15) | S |
| I7 | **Les données du site peuvent être effacées** | C’est une PWA : la musique gardée vit dans le stockage du site. Vider les données du site (Réglages › Safari › Avancé › Données des sites), retirer l’icône de l’écran d’accueil, ou une éviction sous pression de stockage effacent tout, sans que Melos le sache | **Fait le 8 décembre, publié** (la phrase qui le disait sur l’écran « Sur cet iPhone » est partie avec D7 ; la détection et le toast restent) : le Mac garde un témoin de ce que l’appareil garde (`offline-devices.json`, `/api/offline/device`), republié à chaque lancement ; si le stockage est vide alors que le témoin dit le contraire, un toast l’annonce (« 33 titres mis sur l’iPhone n’y sont plus. ») avec **Les remettre**, qui relance tout en un geste. Un témoin par stockage : l’app de l’écran d’accueil et un onglet Safari ont chacun le leur, sinon l’onglet croirait perdu ce que l’app garde. Preuve : réserves et base effacées, toast au bon compte, 33 titres revenus ; témoin rendu périmé exprès, réécrit au lancement. Mutations : sans la republication, « Un titre » au lieu de 33 ; sans la séparation, un onglet neuf annonce « 4 titres … n’y sont plus ». Limites : deux iPhone partageraient le même témoin ; une éviction réelle par iOS n’a pas été observée | M |

**Le nom du geste, tranché le 8 décembre par l’implémentation : « Mettre sur l’iPhone »**, et « Retirer de
l’iPhone » pour défaire ; l’écran s’appelle « Sur cet iPhone ». Le libellé suit l’appareil (« Mettre sur
l’iPad », « Mettre sur le téléphone »). C’est un verbe qui dit où va la musique, et il se lit seul dans
un menu, à la fin du groupe des actions d’écoute, juste avant « Aller à l’artiste » (`docs/captures/hors-ligne-geste-iphone.png`).
« Sur cet iPhone » en entrée de menu se lit comme un état, pas comme une action ; « Mode hors ligne »
promet un interrupteur global qui n’existe pas. L’écran qui en découle : `docs/captures/hors-ligne-ecran-iphone.png`.

Trois choses à tenir pendant l’implémentation, pour que ce soit intégré et pas posé à côté :

- **Un seul titre, deux endroits.** Ce qui est sur le téléphone reste le même titre de la bibliothèque : pas
  de doublon, pas de seconde fiche. La copie locale est un fichier de plus pour le même identifiant, et le
  lecteur prend la copie locale quand elle existe.
- **Le téléchargement du Mac et celui du téléphone ne se mélangent pas** à l’écran : l’écran
  Téléchargements suit ce que le Mac va chercher sur le catalogue ; l’écran « Sur cet iPhone » suit ce qui
  est déjà là et part sur le téléphone. Deux choses différentes, deux endroits.
- **La place n’est pas la contrainte** : l’iPhone d’Aurélien a 128 Go et moins de 30 Go occupés, donc on
  n’évince rien par défaut. `navigator.storage.persist()` est demandé au premier geste pour que le
  navigateur ne nettoie pas de lui-même, et l’espace utilisé est affiché, sans politique d’éviction
  automatique tant que ce n’est pas nécessaire.

Référence de taille : un titre en m4a pèse 3 à 4 Mo, donc 500 titres font environ 2 Go. Toute la
bibliothèque tient sur l’appareil ; la limite est le temps de transfert, pas le disque.

Ce qui n’est pas une option : garder le Mac éveillé capot fermé demande `sudo pmset -a disablesleep 1`,
qui fait chauffer la machine et qu’il faut défaire après. À ne pas proposer comme réglage par défaut.

## 14. Importer de la musique, d’un seul geste

Aujourd’hui l’import lit les tags des fichiers et s’arrête là (`library.import_folder`) ; il n’y a
**pas de lien avec le catalogue à l’import**, et aucun chemin pour faire entrer un fichier isolé. Trois
besoins, un seul geste : on choisit un dossier ou un fichier, et Melos décide.

| # | Chantier | Aujourd’hui | Ce que ça change | Taille |
|---|---|---|---|---|
| J1 | Un bouton, un seul | **Serveur fait le 7 décembre** : `POST /api/library/import` accepte `{path}` (dossier ou fichier) et `{paths}` mêlés, un seul job ; `GET /api/fs` distingue dossiers et fichiers, la feuille de la page Fichiers les propose. **Écran fait le 8 décembre (Opus 5.5, dans la session), publié** : une seule feuille « Importer » remplace « Importer un dossier » et « Importer des fichiers » (Bibliothèque, page Fichiers, Réglages, accueil) ; on parcourt le Mac, sans sélection le bouton importe le dossier ouvert, des fichiers touchés il importe ceux-là (« Importer 2 fichiers »), et le bilan affiche les albums reconnus au catalogue. Parcours au doigt sur un serveur vierge : 2 fichiers choisis → 2 ajoutés, puis le dossier → 30 ajoutés et 2 inchangés. Mutation : le bouton qui importe toujours le dossier ajoute 4 titres au lieu de 2 | **Un bouton « Importer de la musique »**, toujours au même endroit, qui accepte un dossier ou des fichiers | S |
| J2 | Un dossier qui est un album | **Serveur fait le 7 décembre, publié** : après l’écriture des lignes, un groupe de trois pistes au même album et au même artiste est cherché au catalogue (artiste et titre par `name_key`, mentions d’édition retirées) ; s’il est trouvé, `deezer_id`, pochette, année et numéros de piste sont posés, et les pistes rejoignent la fiche existante au lieu d’en créer une seconde. Trois preuves de mutation (seuil de trois pistes, contrôle d’artiste, rattachement). **Exercé contre le vrai catalogue le 8 décembre** (worker DeepSeek, liens vérifiés sur l’API publique) : Discovery de Daft Punk et celui d’ELO reliés chacun au bon disque, deux pistes et un dossier en vrac sans aucune requête, un faux album sans lien. Deux défauts trouvés et corrigés le même jour : une mention d’édition entre parenthèses partait dans la requête (« Moby Play (Deluxe Edition) » ne trouve rien, une seconde recherche part maintenant sans elle) et l’année d’une réédition restait dans le titre comparé (« Discovery (Remastered 2011) » restait « discovery 2011 » ; le groupe entier part). Vérifié ensuite contre l’API : Play, Discovery remasterisé, Nevermind 20e anniversaire reliés au bon disque. Trois tests, deux mutations. **Limite assumée** : un album que le catalogue nomme autrement (« Cross » de Justice, que Deezer appelle « Justice » ou « † ») ne se relie pas ; pas de rapprochement sur la seule liste de titres, qui risquerait de faux liens | Détection (même album, même artiste, plusieurs pistes), recherche du **même album au catalogue**, et si trouvé : pochette officielle, tracklist, numéros de piste, rattachement à la fiche existante au lieu d’en créer une seconde. C’est le cas PNL : les fichiers sont locaux, la fiche vient du catalogue | M |
| J3 | Un dossier de musique en vrac | **Serveur fait le 7 décembre, publié** : aucune recherche catalogue hors album cohérent (moins de trois pistes, titres d’album tous différents) ; le comportement d’import existant est conservé, aucun album n’est créé à partir du nom du dossier | Import silencieux en titres, sans création d’album si les tags ne dessinent pas un album cohérent | S |
| J4 | Un fichier seul, ou un fichier déjà présent | **Fait le 7 décembre (0.4.1)** : `tests/test_import_single_file.py` prouve l’import d’un m4a isolé (album créé, fichier d’origine intact par taille, date et SHA-256), le second import « inchangé », et le refus net d’une extension illisible. **Adoption faite le 7 décembre** (voir A11). **Reste** le fichier isolé à l’import, avec J1 | Accepter un fichier isolé à l’import, et adopter un fichier déjà dans le dossier musique sans créer de doublon | S |

## 15. Décisions prises, et ce qui reste à trancher

**Décision du 1er janvier 2027 : Melos devient 100 % Cloud (un seul fonctionnement, suppression du serveur local).**
Après un défaut concret où `Melos.app` redémarrait en mode local (ignorant `~/.config/melos/cloud.json` faute de `defaults write`) et laissait les téléchargements du téléphone bloqués en file D1, Aurélien a validé la suppression complète de l’ancien serveur Python/SQLite (conservé dans l’historique Git sous le tag `v0.5.6`).
- **Backend unique** : `cloud/` (Cloudflare Worker + D1 + R2 + Passkeys + Cron).
- **PWA unique** : `static/` débarrassée des embranchements local/cloud et des vues locales mortes (`backup.js`, `files.js`, `jobs.js`, `qrcode.mjs`). Ajout des 3 nouveaux packs de pochettes de mix (*Chrome liquide*, *Pixel art*, *Peinture abstraite*).
- **Coque macOS unique** : `desktop/MelosApp.swift` 100 % Cloud, lecture directe de `~/.config/melos/cloud.json`, écran natif de configuration, lancement automatique de l’agent (`melos.cloud_sync agent --interval 15`), relances progressives (5/15/30 s), sauvegarde D1 et import natif vers R2 (glisser-déposer + `pickAndPush`).
- **Moteur Python réduit** : `melos/` ne garde que le pipeline d’ingestion domestique sans serveur HTTP ni SQLite applicatif (`cloud_sync`, `downloader`, `scoring`, `ytmusic`, `deezer`, `audio`, `loudness`, `covers`, `tags`, `config`, `text`).

**Décision du 31 décembre 2026 (branche `feat/cloud`) : variante 100 % Cloudflare pour un usage H24 à 0 €.**
Aurélien a validé l’option 2 : un Cloudflare Worker unique (Workers Static Assets + API) branché sur
D1 (SQLite avec `fts5`) et R2 privé (streaming `Range` 206/416, garde-fou à 9,5 Go sous le plafond
gratuit de 10 Go), sans nom de domaine payant (`*.workers.dev`). Authentification mono-utilisateur
embarquée dans le Worker (mot de passe PBKDF2-SHA256 + Passkeys Face ID / Touch ID via WebAuthn,
cookie `HttpOnly; SameSite=Lax; Secure` de 90 jours) + `Bearer` token séparé pour le CLI Mac
(`melos/cloud_sync.py`). Le Mac reste le poste d’ingestion (`yt-dlp` sur IP domestique, push vers
R2/D1) et la coque `Melos.app` accepte désormais `cloudURL` pour afficher directement l’instance
cloud tout en gardant le mode local inchangé. Détail de déploiement dans `docs/CLOUD.md`.
*Complément du 31 décembre 2026* : agent Mac allégé (imports paresseux, `SIGTERM`/`MELOS_PARENT_PID`) intégré en processus enfant de `Melos.app` en mode Cloud (point du Dock visible, arrêt immédiat à `⌘Q`, glisser-déposer audio vers R2), Cron quotidien Cloudflare (`0 4 * * *` : Mix du jour, Radar, rétention 30 j, ménage WebAuthn), sauvegarde locale D1 (`melos.cloud_sync backup`, `/api/sync/export-db`) et `database_id` sorti dans `cloud/wrangler.local.jsonc` (ignoré par Git).

**Audit du 9 décembre 2026 au soir : trois agents Opus 5.5, en lecture seule, sur la 0.4.11.** Ils ont
couvert la logique du serveur, la logique de l’interface et le design (42 routes capturées à trois
tailles, WebKit). Leurs rapports vivent hors du dépôt, dans
`~/.hermes/profiles/promethee/cache/scratch/audit-{serveur,client,design}/RAPPORT.md`. Ce qui a été
corrigé sans décision est inscrit dans `docs/ETAT.md` ; ce qui reste attend un choix d’Aurélien et se
liste ci-dessous. Deux constats de l’audit serveur sur le masquage (le mix déjà tiré, la Découverte de
la semaine) sont **traités par la décision B** : un mix garde la ligne, éteinte, et le lecteur la saute.

**Décisions du 10 décembre 2026 (nuit du 9), sur les tailles et les découvertes.** Aurélien a
tranché les six questions posées après l’audit.

- **Les quatre mix ont une taille fixe, et elle ne dépend plus de la durée moyenne.**
  - **Mix quotidien : 30 titres**, tous les jours. Il visait 40 à 60 selon la durée de la
    bibliothèque ; les parts restent un tiers, un quart, un quart et un sixième, calculées sur 30.
  - **Nouveautés : les 30 derniers titres aimés, sans limite de date.** Il prenait les titres ajoutés
    depuis un mois, ou les trente derniers ajouts, le plus grand des deux : une écoute de passage
    aimée aujourd’hui n’y entrait pas en tête. Le tri passe à la date du like.
  - **En boucle : les 30 titres les plus écoutés des deux dernières semaines.** Déjà borné à trente,
    rien ne change.
  - **Découverte : 20 titres par semaine.** La taille était libre ; elle est fixée.
- **Fait le 10 décembre, sur `main`, pas publié** (commits `bb1b493` et `4bf67ec`, fusion
  `2b2e0e6`) : les quatre tailles, les aimés seuls dans les mix, le quotidien sans découverte, le
  registre qui ne se purge plus. Preuve : 1 440 tests, huit mutations vues rouges, deux tests qui
  figent les nouvelles tailles ; `docs/ETAT.md` § « Le retrait d’un titre et sa Corbeille ».
- **Une découverte déjà proposée ne revient plus jamais.** Pas douze mois : jamais, ni dans
  Découverte, ni dans la part « découverte » du mix quotidien. Chaque proposition s’inscrit dans un
  registre. Si le catalogue n’a pas vingt nouveautés jamais proposées, la semaine en donne moins
  plutôt que de se répéter. Un titre découvert, puis aimé à la main, redevient un titre de la
  bibliothèque et suit les règles communes.
- **Le masquage quitte le cœur.** Plus de cœur barré : le cœur garde son seul sens (aimé ou non), et
  l’état masqué se dit par une icône d’œil barré, dans la ligne et dans l’entrée du menu. Le titre
  masqué reste éteint.
- **Un titre masqué est hors circuit, partout.** Il ne sort ni dans le mix quotidien, ni dans En
  boucle, ni dans Nouveautés, ni dans Découverte, ni dans un mix d’artistes, ni au lancement d’un
  album ; il se joue seulement si on clique sa ligne, et « Lire ensuite » sur ce seul titre.
- **Réglages › Réseau garde son texte.** Il nomme Tailscale et donne la consigne d’installation :
  exception assumée à la règle d’interface, comme l’import Spotify. Rien à corriger.

**Le hors ligne reste un geste du téléphone, et son vocabulaire ne bouge pas (10 décembre 2026).**
Aurélien a écarté la préparation depuis le Mac : elle demanderait une liste d’envies côté serveur et un
transfert repris à la prochaine ouverture de l’app, pour un confort qu’il ne veut pas. Le geste vit donc
uniquement sur le téléphone, et son nom est validé tel quel : « Mettre sur l’iPhone » dans le menu,
« Sur cet iPhone » pour l’écran, le nom de l’appareil s’adaptant de lui-même. Aucun renommage, aucune
entrée nouvelle côté Mac.

**« Toute la bibliothèque » sur l’iPhone suit les cœurs (17 décembre 2026).** Elle copiait la liste des
titres aimés au moment du clic, puis ne bougeait plus : un titre aimé ensuite ne partait jamais, et la
ligne « Toute la bibliothèque » ne se proposait plus, donc rattraper voulait dire tout effacer et tout
remettre. Décision d’Aurélien : une fois mise, elle suit. Un cœur posé part sur le téléphone dès que
l’app est ouverte et que le Mac répond ; un cœur retiré fait quitter le téléphone, comme il fait quitter
la bibliothèque du Mac, sauf si un album, une playlist ou un mix gardés réclament encore le titre.
Conséquences : pas de « Mettre sur l’iPhone » sur la fiche artiste, ni de liste « ce qui est sur
l’iPhone » (tout y est) ; aucun texte nouveau à l’écran ; le transfert ne marche qu’app ouverte (règle
d’iOS), la file reprend à chaque réouverture. Le geste reste sur le téléphone : la décision du 10 décembre
tient, le Mac ne garde aucune liste d’envies.

**Réglages › Réseau : une seule adresse installe le téléphone, et l’écran le dit (10 décembre 2026).**
L’écran proposait toutes les adresses en clair, QR compris. Une application installée depuis une adresse
en clair ne peut rien garder hors ligne, par règle du navigateur : la fonction existe alors sans se voir,
et c’est ce qui a fait croire qu’elle n’existait pas. Décision : l’adresse HTTPS du tailnet passe en
tête avec le QR, chaque adresse porte une phrase qui dit ce qu’elle permet, et l’absence d’adresse sûre
se dit au lieu de disparaître. Conséquence pour l’installation : l’app se réinstalle depuis
`https://<machine>.<tailnet>.ts.net`, Tailscale allumé.

**Trois arbitrages du 10 décembre 2026, au matin.**

- **Le bloc « Identifiants Spotify » quitte les Réglages.** Décidé par Aurélien : « je pense que ça sert
  pas ». Le bloc disparaît de Réglages › Avancé. Conséquence assumée : la voie par l’API Spotify devient
  inatteignable depuis l’interface, donc un lien de playlist de plus de cent titres n’importe que les
  cent premiers. Le fichier CSV reste la voie complète, et la page publique reste la voie sans compte.
- **La mesure de consommation d’une lecture est abandonnée** (P6). Elle demandait `powermetrics`, donc
  les droits administrateur, pour un chiffre qui ne change aucune décision. Elle sort de la feuille de
  route.
- **La file commune ne se synchronise pas entre deux fenêtres ouvertes, et c’est assumé.** La file est
  commune au chargement : l’appareil qui ouvre l’app lit l’état partagé, celui qui joue l’écrit. Si la
  fenêtre du Mac reste ouverte pendant qu’on lance un titre sur l’iPhone, le Mac ne le voit pas, et
  jouer sur le Mac écrase ensuite l’état du téléphone. Décision d’Aurélien : on vit avec, il ferme la
  fenêtre quand il utilise le téléphone. Le corriger demanderait une veille permanente de la file sur
  chaque appareil ouvert.

**Décision du 10 décembre 2026 : un seul état, aimé ou pas. Retirer le like sort le titre de partout.**
Aurélien a tranché la logique d’ensemble, et elle est plus simple que ce qu’on avait.

- **Les quatre mix automatiques ne jouent que des titres aimés.** Le quotidien, « Nouveautés »,
  « En boucle » et un mix d’artistes puisent dans la bibliothèque, c’est-à-dire dans les titres aimés.
  Seule **Découverte** propose des titres non aimés, par nature.
- **Le mix quotidien perd sa part découverte.** Les découvertes vivent désormais dans Découverte, qui
  en donne vingt par semaine. Le quotidien reste un mélange de bibliothèque : un tiers de ce qui
  tourne, un quart de négligés, le reste en exploration. C’est un ajustement de D9.
- **Retirer le like sort le titre de partout, immédiatement** : bibliothèque, quatre mix, découverte,
  recherche, playlists. Il ne se joue plus dans rien, comme un titre jamais aimé.
- **La ligne reste trente jours, invisible, avec son historique d’écoute.** Réimporter le fichier
  pendant ce délai le restaure tel qu’il était, statistiques comprises : c’est le retour en arrière,
  et il ne coûte aucune interface. Passé le délai, la ligne part avec ses écoutes.
- **Le fichier n’est jamais supprimé chez Aurélien.** Pour un titre importé, la ligne s’efface, le
  fichier reste où il est. Pour un titre que Melos a téléchargé, le fichier va à la corbeille du Mac,
  récupérable depuis le Finder, puis la ligne part. Même geste, même effet visible dans l’application,
  seule la destination du fichier diffère.

Ce que ça corrige, relevé par Aurélien lui-même et vérifié dans le code : « En boucle » ne filtrait
pas les aimés (`loop` prenait tous les titres écoutés), et la part « ce qui tourne » du quotidien non
plus (`pools["rotation"]` prend tout titre écouté récemment). Un titre non aimé pouvait donc être
proposé, ce qui contredit la règle. « Nouveautés » et les mix d’artistes filtraient déjà.

**Ce qui reste visible d’un titre retiré, et pourquoi.** Aurélien a relevé trois endroits où la ligne ne
disparaît pas aujourd’hui, et il a raison : la page album, où la tracklist est celle de l’album
(`library.album_tracklist` lit `t.album_id = ?` sans filtre de like), et la barre de lecture, qui garde
l’objet du titre en mémoire. S’y ajoute le lecteur plein écran. Dans ces trois endroits, le cœur reste
cliquable, et un retrait par erreur se répare d’un clic. La règle retenue : **retiré veut dire hors de
la bibliothèque, des mix, de la recherche et des playlists, mais la page de l’album continue de montrer
le titre, comme « absent de ta bibliothèque », avec un cœur vide qui le ramène.** Ce n’est pas une
trace dans la bibliothèque, c’est la vue catalogue qui fait son travail.

**Une Corbeille, dans la barre latérale (décision du 10 décembre 2026).** Plutôt qu’une ligne en bas de
la Bibliothèque, Aurélien veut une Corbeille, comme sur un ordinateur, **placée entre Téléchargements
et Réglages dans la barre latérale** (tranché le 10 décembre). Elle contient les titres dont le
like a été retiré, quel que soit leur origine, et elle permet de les réhabiliter ou de vider la
corbeille. C’est le seul endroit où un titre retiré se retrouve hors de son album.

- **Ce qu’elle contient** : les titres dont `removed_at` est posé, du plus récent au plus ancien, avec
  leur pochette, leur album, et un geste **« Récupérer » portant l’icône du cœur**, qui les rallume avec leur historique d’écoute et
  leurs places en playlist.
- **Trente jours, puis balayage** : au-delà, la ligne part avec ses `plays`. Pour un titre importé, le
  fichier reste où il est. Pour un titre téléchargé par Melos, le fichier part à la corbeille macOS, où
  il reste récupérable depuis le Finder.
- **Le fichier ne bouge plus au retrait.** Il reste en place pendant les trente jours, ce qui rend la
  réhabilitation instantanée et complète pour les deux origines. C’est la purge, à trente jours ou par
  « Vider la corbeille », qui décide du sort du fichier.
- **Vider la corbeille** efface tout de suite les lignes et leurs écoutes. Rien ne revient par un
  réimport, sauf à re-télécharger le titre.

Ce que la Corbeille ne montre pas : les fichiers déjà confiés à la corbeille macOS par une purge
précédente. Ils sont hors de portée de Melos, c’est le Finder qui les rend.

**Une playlist « Importés » (décision du 10 décembre 2026).** Aurélien ne veut pas de filtre dans la
Bibliothèque, il veut une entrée à part, comme le fait Spotify pour ses listes système. Une entrée
« Importés » dans la section Playlists de la barre latérale, alimentée toute seule par les titres venus d’un import,
en lecture seule : on n’y ajoute et on n’y retire rien à la main. Elle ne liste
pas les titres retirés.

**Ce qu’il faut construire.** Une colonne `removed_at` sur `tracks` (migration 18), posée au retrait
du like et effacée par un like ou par un réimport du même chemin. Tout ce qui liste ou propose filtre
`removed_at IS NULL`. Le balayage des trente jours efface les lignes et leurs `plays`. Aucune route de
restauration : c’est la réimportation qui ramène le titre.

**Copier les fichiers importés dans le dossier de Melos : écarté, et pourquoi.** Aurélien a proposé de
copier chaque fichier importé dans `~/Music/Melos`, pour que le retrait supprime une copie que Melos
possède. L’idée a été examinée et écartée pour trois raisons. Elle double l’espace disque de toute
importation, alors que la bibliothèque importée peut peser des dizaines de gigaoctets. Elle crée deux
vérités, et le fichier qu’il modifie ou déplace n’est plus celui que Melos joue. Et elle ne sert à rien
au but visé : l’option A fait déjà disparaître le titre de l’application, fichier intact, sans risque de
supprimer quoi que ce soit. Elle garde un intérêt, la robustesse quand le dossier d’origine est
débranché, et se reproposera le jour où Melos devra posséder ses fichiers, pas avant.

**« Importés » et le tri par défaut : faits le 10 décembre 2026 (Prométhée), publiés en 0.4.24 le 11 décembre.**

- **La liste « Importés » existe**, comme la décision ci-dessus le demande : une ligne système de la
  table `playlists` (type `imports`), créée avec la base comme le Radar, sans lignes à elle dans
  `playlist_tracks`. Son contenu est la requête des titres dont la source est `import`, encore visibles, du plus
  récent au plus ancien ; le compte, la durée et la mosaïque suivent la même requête. Elle apparaît en
  tête de la section Playlists (barre latérale du Mac et onglet de la Bibliothèque), seulement quand
  elle a au moins un titre, et toute écriture y est refusée (`409 playlist_locked` : ajouter, retirer,
  renommer, supprimer, réordonner, changer l’image). `?radar=0` ne la retire pas : elle n’est pas le
  Radar. Preuves : `tests/test_imports_playlist.py`, cinq tests ; trois mutations vues rouges (filtre
  d’affichage retiré, `removed_at` ignoré dans le contenu, verrou des écritures levé) ; sur un serveur
  d’essai, 13 fichiers importés donnent « Importés · 13 titres » en tête de la grille, la page range du
  plus récent au plus ancien et ne porte ni « Ajouter des titres » ni les entrées Renommer et Supprimer
  du menu ; captures à 402 et 1 440 px, zéro erreur JavaScript. Le contrat est à jour
  (`docs/contrat.md`, avec les trois types de liste : à soi, Radar, Importés).
- **Le tri par défaut de la Bibliothèque passe à « Ajout récent »**, demandé par Aurélien le
  10 décembre : titres, albums et artistes s’ouvrent sur ce qui vient d’arriver, le classement
  alphabétique restant à un geste dans le bouton de tri (il reste le premier choix de chaque liste,
  donc la valeur par défaut du bouton). L’onglet Playlists gagne le même choix (ajout récent, ou nom) :
  les listes système gardent leur place, les playlists à soi se rangent entre elles. Preuve : captures
  à 402 et 1 440 px (« Ajout récent » écrit à côté de l’icône de tri à 1 440, première ligne « Dernier
  métro » dans l’ordre d’import, albums dans l’ordre d’import et non alphabétique), suite complète
  verte. Le tri reste un état de la vue, pas une préférence enregistrée : chaque ouverture repart sur
  « Ajout récent ».

**La fiche catalogue reprend le dessin de la page album (décision du 10 décembre 2026).** La fiche
catalogue (`#/disque/<id>`, l’album d’un artiste qu’on ne possède pas encore) a été oubliée quand la
page album a été refaite. Elle garde le sous-titre « Dans tes titres aimés » avec sa coche, l’ordre de
colonnes inverse et ses rangées qui sautent de 44 px. Elle s’aligne sur la page album : même ordre,
même sous-titre, et les éléments d’un autre temps disparaissent.

**Fait le 10 décembre 2026, sur `main`, pas publié** (commit `64e53c5`, fusion `e98c435`) : la ligne
d’album est devenue `AlbumRow` dans `ui.js`, et la page album, la fiche catalogue et l’album du panneau
du Mac la partagent. Mesuré : page album et fiche catalogue identiques (iPhone 60 px de haut, cœur
264–304, durée 308–342, ⋯ 346–386 ; Mac 56 px), panneau aligné sur ses sept lignes, zéro écart de
géométrie sur la page album, 58 captures sans débordement, 1 450 tests. Le reste de l’audit a suivi
dans la même nuit, `docs/ETAT.md` porte les preuves.

**L’accueil par type (décisions d’Aurélien du 10 décembre 2026).** Il voulait que « Reprendre » montre
aussi des albums, des playlists et des mix personnels écoutés (pas les mix du jour), que « Ajouts
récents » parte (ses titres sont dans Nouveautés), que les playlists remontent, et une section
d’albums écoutés récemment. Trois arbitrages :

- **Reprendre est un seul flux**, du plus récent au plus ancien, avec le type écrit sur chaque carte
  (titre, album, playlist, mix personnel).
- **La section d’albums montre les albums écoutés récemment**, même ajoutés depuis longtemps.
- **Clic droit sur un titre, « Ouvrir dans le panneau »** ouvre le morceau et ses paroles, comme
  l’onglet Paroles du panneau. Sur Mac, l’entrée remplace « Paroles » dans le menu d’un titre plutôt
  que de s’y ajouter (deux entrées feraient la même chose) ; sur iPhone, « Paroles » reste.

Ordre de l’accueil : Reprendre, Mix du jour, Tes playlists, Albums écoutés récemment, Mes mix, Radar.
Ce que ça engage : le journal d’écoute retient l’album, la playlist ou le mix personnel dans lequel on
écoutait (schéma 19). **Fait le 10 décembre 2026 sur `lot/accueil`, non fusionné** ; preuves dans
`docs/ETAT.md`, avec H4b (le panneau qu’on ouvre en glissant), fait dans le même lot.

**Restant de l’audit, sans décision, à corriger ensemble** : la file commune qui n’est pas commune
quand la fenêtre du Mac reste ouverte ; et un album ou une playlist mis sur l’iPhone qui ne suit pas
ses changements. Les deux demandent deux appareils réels et attendent leur fenêtre.


**Décision du 9 décembre 2026 : masquer un titre, depuis son album seulement.** Aurélien voulait
pouvoir écarter un interlude ou un titre qu’il n’aime pas dans un album qu’il adore, sans sortir le
titre de sa bibliothèque. Trois pistes ont été posées : ne plus aimer les titres téléchargés avec un
album (écarté, un titre possédé et non aimé resterait proposé dans les mix sans jamais expirer), un
dislike indexé sur l’ISRC valable partout (écarté pour l’instant, deux portées pour un même mot), et
un état propre au titre, posé depuis sa ligne d’album. C’est la troisième qui est retenue : le titre
reste aimé, reste sur le disque, se joue si on clique sa ligne, et quitte seulement les propositions.
Le mot de l’interface est **masquer**, pas dislike : « aimer » veut déjà dire « dans ma bibliothèque »,
et un second vocabulaire aurait brouillé le premier.

**Précision du même soir (option B) : masquer depuis toute ligne, et l’état se voit partout.** Après la
relecture de la 0.4.11, Aurélien a choisi que « Masquer ce titre » reste dans le menu de toute ligne
qui contient un titre de la bibliothèque (album, playlist, mix, découverte, recherche), et qu’un titre
masqué s’affiche éteint avec son cœur barré partout où il apparaît. La règle de lecture est la même
partout et vit dans le lecteur (`static/js/muted.js`) : un titre masqué ne part que s’il a été choisi
lui-même, par un clic sur sa ligne ou « Lire ensuite » sur ce seul titre ; « Lire », « Aléatoire »,
« Tout lire », l’ajout d’une collection à la file et le passage au titre suivant le sautent. Un mix
déjà tiré le garde à sa place, éteint, et le lecteur le saute ; le tirage suivant l’exclut. Une
découverte du catalogue qui n’est pas dans la bibliothèque ne se masque pas : il n’y a pas de titre
à marquer, et le registre des propositions ne la remontre pas avant douze mois.

**Décision du 9 décembre 2026 : aucune statistique d’écoute pour l’utilisateur.** « Ton mois » et
« Ton année » disparaissent de l’interface : pas de bouton dans l’accueil, pas de page dédiée, pas de
lien dans les Réglages. Le serveur peut continuer de calculer ces chiffres (`melos/stats.py`) si un
usage interne les demande, mais rien n’est montré. La seule chose d’écoute qui reste accessible est
l’**Historique**, à sa place dans les Réglages. La raison dite par Aurélien : il ne veut pas d’un
« Spotify Wrapped » permanent, garder le bilan de l’année pour un moment unique.

**Décision du 9 décembre 2026 : plus de motif récurrent dans l’interface, et un nouveau logo.** Le
motif des trois bandes, que `DESIGN.md` appelle « la signature », quitte l’application : il est dans le
logo, dans les pochettes de remplacement, dans le chargement, dans les en-têtes de playlist et dans les
pastilles. Aurélien n’en veut plus nulle part, et ne veut pas non plus d’un autre motif qui reviendrait
partout. Sa demande : « une interface clean, très belle, moderne », sans thème récurrent, et un logo
moderne, lisible, qui tient dans un document et dans l’interface, ni cliché ni original pour le plaisir.
Changer le logo entraîne la régénération de toutes les icônes et la réécriture de `DESIGN.md`.

**Précision du même jour : remplacer les bandes est permis, un motif récurrent ne l’est pas.** Là où une
bande tenait un rôle (pochette sans image, chargement, état vide), l’agent peut poser autre chose s’il le
juge plus beau : une initiale, un aplat, un séparateur, un élément classique d’interface, éventuellement
venu d’une bibliothèque de composants. Ce qui reste interdit est un signe qui reviendrait partout et
ferait office d’identité, comme les bandes le faisaient.

**Confirmé le 9 décembre : le bilan annuel et le bilan mensuel disparaissent de l’interface.** Aurélien
les a tranchés deux fois. Ce qu’il veut garder est un rendez-vous de décembre, une fois par an, pas une
page permanente : le calcul et la vue restent donc dans le dépôt, non exposés, et rien dans l’interface
ne doit les annoncer d’ici là.

**Décision du 9 décembre 2026 : un seul mix quotidien, quatre mix en tout.** Les trois mix du jour sont
ramenés à un, parce qu’Aurélien écoute un seul genre et que trois mix de même genre ne peuvent pas se
distinguer. La liste des mix devient : le **Mix quotidien**, qui mélange dans des proportions fixes ce
qu’il aime en ce moment, ce qu’il aimait et n’a pas écouté depuis longtemps, ce qu’il a entamé sans
l’explorer, ce qu’il aime chez des artistes peu parcourus, et une petite part de découvertes ; **En
boucle**, les plus écoutés récemment ; **Nouveautés** ; **Découverte**, hebdomadaire. Les propositions
d’un mix par thème (l’heure, la matière sonore, la profondeur d’album) sont abandonnées : elles ne
différenciaient pas assez ses écoutes. Le principe retenu est celui de Spotify, énoncé par sa propre
salle de presse en 2018 : un mix par groupe de goûts, fait de beaucoup de familier et d’un peu
d’inédit, moins aventureux que la playlist de découvertes hebdomadaire.

**Décision du 9 décembre 2026 : les surtitres des en-têtes tombent.** Le libellé en petites capitales
au-dessus du titre d’une page (« Mix du jour », « Artiste », « Playlist ») n’est pas un ornement : il
héritait du cadre des cartes de genre. Ni le cadre ni le texte ne restent, sur aucune page, sauf une
exception qui porte une information réelle, listée et justifiée page par page.

**Décision du 9 décembre 2026 : on aime un artiste, il n’y a plus de cloche pour s’abonner au Radar.**
Aurélien : « je préfère qu’on mette des likes sur les artistes plutôt que des cloches ». Aimer un
artiste fait les deux choses à la fois : il entre dans la bibliothèque, parmi les artistes suivis, et le
Radar le surveille pour annoncer ses sorties. Le geste existe donc une seule fois, au même endroit que
le cœur d’un titre, et l’état suivi se lit dans la bibliothèque comme dans le Radar. Le bouton
« Suivre » à cloche disparaît des fiches d’artiste.

**Décision du 9 décembre 2026 : « En boucle » et le mix quotidien partagent leurs titres.** Aurélien :
le tiers du quotidien fait de ce qu’il écoute activement ces temps-ci est « par essence » dans « En
boucle », « c’est normal », et il n’y a « pas besoin d’avoir de règles entre les deux ». La règle qui
les séparait (posée la nuit même par D9) est retirée. Celle de « Nouveautés » reste : le quotidien laisse
ses titres de côté quand la bibliothèque a de quoi remplir les deux, et les reprend sinon.

**Décision du 9 décembre 2026 : les pages larges gardent leur construction, la droite de l’en-tête
reçoit les titres aimés de l’artiste.** Des trois directions de G6, aucune n’est retenue : le bandeau
(B) lui plaisait, mais Deezer ne renvoie qu’une photo par artiste, la même que l’avatar rond ; un bandeau
fait de cette photo floutée derrière elle-même ne vaut pas une vraie bannière. L’encart gris « 4 titres
likés » quitte le dessous de l’en-tête pour l’espace vide à droite, et se dessine (G8) Précisé le même jour :
l’en-tête grandit un peu pour réduire ce vide, le bloc reste beau à zéro titre aimé, la fiche de l’iPhone
ne se refait pas, et l’album, la playlist et le mix ne changent pas (ils lui conviennent).

**Décision du 9 décembre 2026 : le cœur est l’icône de la Bibliothèque, qui garde son nom.** La
Bibliothèque est la liste de ce qu’il aime ; le même cœur sert à aimer un titre, un album, un artiste et
à désigner la Bibliothèque dans la navigation. « Mes likes » et « Mes titres likés » ont été envisagés
et écartés par Aurélien : « on garde le nom Bibliothèque ».

**Décision du 9 décembre 2026 (soir) : H4 garde trois gestes, et rien d’autre.** Aurélien a choisi sur
les quatre restants : **réordonner une playlist en faisant glisser ses titres**, **déposer un titre sur
une playlist de la barre latérale** (sans ouvrir de feuille) et **glisser une carte d’album ou de
playlist vers le panneau de droite** pour l’y ouvrir. Le glisser de plusieurs titres à la fois est
écarté : « aucun de ces gestes » n’est pas retenu, ces trois-là sont à faire. Ils reprennent les
mécanismes déjà en place (H2 pour le dépôt, D1 pour le réordonnancement, H3 pour le panneau), sans
nouveau composant.

**Décision du 9 décembre 2026 (soir) : le mix Découverte accepte un titre déjà entendu, jamais un titre
déjà proposé.** Aujourd’hui la sélection écarte tout ce qui est en bibliothèque. Aurélien veut « plutôt
des inédits », des artistes et des morceaux **récents** (« pas le tube de 2005 que tout le monde
connaît »), mais il admet qu’un titre écouté **une ou deux fois sans être aimé** revienne **plus tard**
dans les découvertes, surtout chez un artiste qu’il aime. Ce qui reste interdit : un titre **déjà
proposé** par une Découverte et **non aimé** ne revient pas. La petite croix « je ne valide pas » a été

**Précision du même jour : ses artistes aimés entrent dans la source, et le haut du classement ne suffit
pas.** La sélection ne doit pas se limiter aux artistes *liés* à ses favoris : les cinq artistes
d’affinité eux-mêmes peuvent fournir des titres du catalogue qu’il n’a pas encore aimés. Et il refuse
« les deux ou trois titres les plus connus » d’un artiste : sur les dix premiers, la sélection prend une
échelle (positions 1, 4 et 7, décalées par artiste et par semaine, bornées à la dixième), pour mêler un
tube, un titre moyen et un plus profond. `top_tracks` ne donne pas de compteur d’écoutes, la position
est le seul signal disponible.

**Deuxième précision, qui remplace la première sur un point : tous ses artistes aimés, pas les cinq**
**d’affinité, et un équilibre entre deux familles de découvertes.** Ses cinq artistes les plus aimés, il
connaît déjà tous leurs morceaux : les prendre comme source ne découvre rien. La source des « artistes
qu’il connaît » est donc **tous les artistes aimés**, plus ceux qu’il écoute ces derniers temps. Une
Découverte doit mêler deux familles : des titres inédits d’artistes qu’il connaît et écoute (la plus
grosse part), et des titres inédits d’artistes qu’il ne connaît pas encore (les artistes liés). La part
se règle par un seul nombre dans `discoveries.py`, et le mélange reste celui de la semaine.

**Sur la popularité, il n’y a que le classement, et il l’accepte.** Deezer ne donne pas de compteur
d’écoutes, seulement une liste ordonnée : la position est le seul signal. Il ne veut donc pas une règle
figée « 1, 4 et 7 » (le 2, 3 ou 5 vaut autant), mais **trois à cinq titres par artiste**, pris dans les
dix premiers avec un décalage déterministe par artiste et par semaine, de sorte que deux artistes ne
servent pas les mêmes rangs et qu’une même semaine ne rejoue pas la précédente.

**Troisième précision : la majorité aux artistes qu’il ne connaît pas, et deux titres au plus chez eux.**
La part est inversée : **70 % de la sélection** vient d’artistes qu’il n’a jamais aimés, **30 %**
d’artistes qu’il aime déjà, pour des titres qu’il n’a pas encore aimés. Le plafond dépend de la famille :
chez un artiste inconnu, **jamais plus de deux titres** ; chez un artiste aimé, trois à cinq, et pas à
chaque semaine, les titres se gardent d’une Découverte à l’autre. Aucune règle de rang figé : trois à
cinq titres pris parmi les dix premiers, décalage déterministe par artiste et par semaine.
proposée puis retirée par lui : rien à ajouter dans l’interface.

**Décision du 9 décembre 2026 (soir) : le bloc des titres aimés d’une fiche artiste perd ses titres.**
Le bloc posé par G8 à droite de l’en-tête lui plaît, mais les trois titres cités en dessous et le « … » qui
les suit ne servent à rien : il ne veut pas lire la liste dans l’en-tête, il veut un chiffre qui parle.
Le bloc garde donc **le nombre renforcé** (« 15 titres likés », plus gros, plus franc), les **mini-pochettes**
des albums, singles ou visuels concernés, et rien d’autre : pas de titres, pas de « … ». La composition est à
recentrer et à rééquilibrer sur la droite de l’en-tête, avec la règle du zéro titre déjà posée. L’iPhone ne
change pas. C’est un travail de design, confié à Opus 5.5, sur images avant application.

**Décision du 9 décembre 2026 (soir) : la pochette d’une playlist montre ses albums, celle d’un mix
garde sa couleur.** Les deux traitements proposés pour G7 ne sont pas retenus tels quels, et le sujet se
découpe par objet.

- **Playlist** : la pochette devient une mosaïque des quatre premiers albums de la playlist, dans
  l’ordre où ils y sont entrés. Un morceau ajouté compte : le premier morceau d’un album le fait
  apparaître. Le serveur le fournit déjà (`covers`, quatre pochettes distinctes dans l’ordre des
  positions), c’est donc un travail de client. Un album : la pochette en plein. Deux : deux moitiés.
  Trois : une grille de deux sur deux, la quatrième case vide. Aucun : la pochette de remplacement
  actuelle, sans les bandes.
- **Mix** : la direction artistique d’aujourd’hui reste, moins les trois bandes. Fond vif, couleur
  franche propre à chaque mix (quotidien, nouveautés, en boucle, découverte), numéro et « MIX »
  conservés, et à la place des bandes un dessin coloré de points, d’anneaux et de cercles, stable d’un
  affichage à l’autre. La forme exacte est à trouver sur images.
- **En-tête d’une playlist** : les deux traitements y font exactement la même chose (3 770 pixels
  changés, les mêmes à 100 %). L’en-tête perd les bandes, la couleur mate de la collection reste : il
  n’y a plus de choix à faire.
- **Logo** : une onde qui se lit comme un M. Les trois directions sont écartées, l’onde seule aussi
  parce qu’elle se lit comme un Z couché, et le dessin doit tenir à 16 px.

Les choix qui commandaient plusieurs chantiers. Ils sont tranchés, avec leur conséquence.

Tranchées par Aurélien le 7 décembre.

| # | Décision | Ce qui en découle |
|---|---|---|
| D1 | **Les playlists à règles disparaissent totalement** | C-28 s’applique tel qu’écrit : code, table `smart_playlists`, routes `/api/smart`, tests et entrées de navigation partent. Migration 9, qui supprime la table et se dit à l’écran |
| D2 | **Supprimer un fichier le met à la corbeille macOS** | A5 change de nature : `unlink` devient un déplacement vers la corbeille (récupérable dans le Finder). **Pas de vue « récemment supprimés » dans l’app** : la corbeille du Finder suffit, décidé le 7 décembre. Melos ne garde donc aucune trace des fichiers supprimés, et le message de confirmation le dit (le fichier va dans la corbeille, il se restaure depuis le Finder) |
| D3 | **Validée le 7 décembre par Aurélien : le libellé de contexte quitte la barre de lecture du Mac.* | * Le bloc de gauche porte pochette, titre et `artiste · album` avec leurs liens ; le contexte s’affiche en tête de la file d’attente du panneau (« Depuis Route de nuit »), et la ligne de progression garde son encre. Fait dans le lot du panneau de droite, publié |
| D4 | **Tranchée le 8 décembre : la vue « Titres likés » est supprimée.** La Bibliothèque est la liste des titres aimés | C-45 fait : `static/js/views/liked.js`, son import, son entrée dans le cache et la règle `.emblem.liked` partent ; `#/likes` mène à la Bibliothèque pour les anciens liens ; `GET /api/liked` reste (contrat, tests) ; `scripts/qa_flow_like.js` vérifie le titre aimé par `#/likes` au lieu de signaler la vue orpheline |
| D6 | **Tranchée le 8 décembre 2026 : aucun compte Apple développeur payant.** La distribution reste signée ad hoc, macOS continue d’afficher son avertissement au premier lancement, et on vit avec | E3 est supprimé (§9) : plus de signature ni de notarisation à prévoir, plus de 99 $/an. La parade reste le clic droit › Ouvrir, écrite dans `docs/RELEASE.md` et dans `AGENTS.md` ; aucune session future ne repropose ce compte |
| D7 | **Tranchée le 8 décembre : l’écran « Sur cet iPhone » n’a aucun texte de consigne.** La section « Sans réseau » (trois phrases : ce qui se joue, laisser Melos ouvert, Safari qui efface) disparaît en entier | À la place, **un transfert qui s’arrête le dit, explicitement, au moment où ça arrive** : le Mac ne répond plus, l’app a été mise en pause par l’iPhone, un fichier n’a pas pu arriver. Un état visible du type « Transfert interrompu », avec ce qui reste et le geste pour reprendre ; aucune phrase d’avance. La détection d’un stockage effacé par Safari au lancement (I7) reste. **Fait le 8 décembre 2026** : la section « Sans réseau » et son CSS partent ; `transferOf` / `haltedLabel` / `resumeTransfer` (`static/js/offline.js`) portent l’état, affiché en une ligne par l’écran « Sur cet iPhone » (« Transfert interrompu · 12 titres restants », Reprendre, jauge éteinte) et par la marque d’une collection (icône d’alerte, « 3/4 ») ; un titre manquant reste dit d’un lancement à l’autre. Preuves : `scripts/qa_flow_transfer_halt.js` en 402 × 874 (Mac arrêté puis revenu, flux muet, suspension et retour au premier plan, flux déchirés, relancement), six phases vertes dans Chromium et cinq dans WebKit (le relancement n’y est pas mesurable), texte de l’écran lu à chaque fois ; deux mutations (état jamais affiché : 6 contrôles en échec ; pas de délai court au retour : 3) font échouer le parcours ; le parcours hors ligne existant reste vert (fresh, torn, break, library : 32 titres sur 32, aucun fichier partiel) ; captures régénérées et relues. Vérifié une seconde fois par la reprise Opus du 8 décembre |
| D8 | **Tranchée le 8 décembre : tous les menus ⋯ suivent un ordre logique, la suppression tout en bas.** Le menu d’un album avait « Supprimer l’album… » au milieu, entre « Changer la pochette » et « Lire ensuite » | Une seule règle pour chaque menu (album, playlist, mix, mix personnalisé, artiste, titre, album du catalogue, historique, file) : écouter d’abord (lecture aléatoire, lire ensuite, file d’attente, ajouter à une playlist), puis garder (mettre sur l’iPhone), puis aller ailleurs (artiste, album), puis modifier (corriger, pochette, renommer), puis exporter, et l’action destructive en dernier, séparée par un trait. Aurélien a laissé refaire la logique de chaque menu si besoin. **Fait le 8 décembre 2026** : `static/js/menu-order.js` range tout menu dont les entrées déclarent leur groupe, `sheets.js` l’applique au menu générique et à celui d’un titre (les deux seuls endroits qui dessinent un menu) ; logique refaite : « Paroles » va dans « aller ailleurs », « Liker » et « Retirer de cette playlist » dans « modifier », l’artiste passe avant l’album partout. Preuves : `tests/test_menu_order.py` (6 cas, dont le rangement de trois menus réels donnés en désordre, et l’inscription obligatoire de tout nouveau menu) ; `scripts/qa_flow_menus.js` relève 19 menus à l’écran en 402 × 874 et 1440 × 900, dans WebKit et dans Chromium, tous conformes (l’album du catalogue demande le réseau) ; mutations : tri neutralisé, 3 tests sur 6 en échec ; tri neutralisé et « Supprimer l’album… » remis au milieu de la source, 12 menus en échec à l’écran |
| D5 | **Tranchée le 8 décembre (Aurélien a laissé le choix) : Exportify reste nommé dans les erreurs de l’import Spotify** | Le message n’apparaît que quand l’import d’une playlist échoue ou s’arrête à 100 titres, sur l’écran dont Spotify est l’objet, et il dit où obtenir le fichier CSV qui débloque : le retirer rend le message moins utile sans rien gagner. Les six tests qui le figent restent ; la règle « on ne nomme pas les services » ne s’applique pas à ce conseil |

### Ce que j’ajouterais, et qui manquait

Trouvé en relisant le code, pas en imaginant : ces cinq points ne sont dans aucune section.

| # | Chantier | Constat | Ce que ça change | Taille |
|---|---|---|---|---|
| A5 | Un fichier supprimé est perdu | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : `melos/trash.py` (`/usr/bin/trash`, puis le Finder) pour la suppression d’un titre, d’une sélection, d’un album et pour la rétention ; un refus garde la ligne et répond `trash_failed` ; une sélection arrêtée en route dit combien de morceaux sont déjà partis ; essai réel sur un fichier jetable, parti dans `~/.Trash` ; remettre `unlink` fait échouer dix tests (vérifié par l’orchestrateur) | Supprimer met à la corbeille macOS. Rien ne se perd par erreur | S, dépend de D2 |
| A6 | Relier un fichier déplacé | **Fait le 7 décembre, publié** : chaque morceau introuvable porte « Retrouver le fichier », avec un navigateur de dossiers, le refus affiché (durée, chemin déjà pris) et le geste « Ce dossier a été renommé ». **Serveur fait le 7 décembre, publié** : `POST /api/tracks/<id>/relink` (fichier du même format, durée à ±5 s, chemin réel non déjà pris, fichier jamais modifié) et `POST /api/tracks/relink-folder` (un dossier renommé se répare d’un coup ; essai réel : 32 reliés, 0 introuvable). Retirer le contrôle de durée fait échouer son test. Le sélecteur est **là** (`views/files.js`, « Retrouver le fichier » et « Ce dossier a été renommé ») | Un bouton « Retrouver le fichier » avec le sélecteur du Mac, qui remet la fiche sur le bon chemin | M |
| A7 | L’état des jobs meurt au redémarrage | **Fait le 8 décembre (Opus 5.5, jalon programmé), publié.** Serveur du 7 décembre : table `jobs` (schéma 10), tout travail resté en cours passe en `interrupted` au démarrage avec une notice, `GET /api/jobs` et `POST /api/jobs/<name>/resume`. Écran du 8 décembre : la notice devient un toast « L’import du dossier X a été interrompu par un redémarrage. » avec **Relancer** et une croix, qui reste jusqu’au geste (un geste, là où l’on est, contre trois pour une section des Réglages ; et une notice qui reste due n’est pas perdue quand le Mac redémarre sans personne devant). Pendant la relance, le toast dit « Import de X en cours · 640 sur 1 280 », puis le résultat (« Import terminé : 230 titres ajoutés, 1 050 déjà là ») ; le radar suit la même voie. Une page restée ouverte pendant le redémarrage reçoit la notice au retour du Mac, sans rechargement. Le refus d’un dossier disparu est maintenant `422 job_not_resumable` « « X » n’existe plus sur le Mac : l’import ne peut pas reprendre. », affiché tel quel (c’était `path_invalid` avec le chemin entier) ; une relance réussie retire la notice côté serveur. Défaut trouvé en route, antérieur : `DELETE /api/notices/job_interrupted%3Aimport` répondait ok sans rien retirer (le routeur ne décode pas le segment), donc la notice serait revenue à chaque ouverture ; la route décode l’identifiant. Preuves : parcours réel sur un serveur d’essai (import de 1 280 fichiers tué à 1 050, redémarrage, `interrupted`, Relancer au doigt à 402 × 874, `running` puis `done` côté serveur, notice retirée, aucun bouton restant), refus prouvé de même (dossier supprimé, 422, 1 980 titres avant et après), croix et radar exercés ; 5 tests ; mutations : passage en `interrupted`, refus du dossier disparu, retrait de la notice à la relance, décodage de l’identifiant (pytest), toast qui attend le geste (mesure dans la page : 1 bouton Relancer après 7,5 s, 0 sans la règle). **Limite** : la relance relit le dossier entier, ce qui était entré avant la coupure revient « déjà là » ; c’est un état repris, pas une reprise au fichier près. Le toast couvre le haut de l’écran sur iPhone tant qu’on n’a pas choisi | L’état des jobs en base, repris au démarrage ou marqué interrompu, avec un bouton pour relancer | M |
| A8 | La discographie s’arrête à 100 albums | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : la fiche artiste suit le lien `next` jusqu’à 1 000 albums ou 10 pages, chaque page en cache ; le Radar garde une seule page par artiste suivi (`follows.RADAR_ALBUMS`, testé). Non vérifié contre la vraie API : le faux client reproduit la forme `{data, total, next}` | Lire les pages suivantes : un artiste à 200 sorties reste complet | S |
| A9 | Réparer le serveur permanent | **Fait le 7 décembre (0.4.1)** : bouton « Réparer le serveur » dans la page Application, qui appelle la route. **Route faite le 7 décembre** : `POST /api/service/repair` réécrit et recharge le LaunchAgent, 409 `not_bundle` hors de l’application (testé avec `launchctl` simulé). Le bouton est dans les réglages (`views/settings.js`) | Un bouton « Réparer le serveur » dans les réglages, qui réécrit le LaunchAgent et le recharge | S |

| A10 | Le volume change d’un morceau à l’autre | **Serveur fait le 7 décembre, publié** : `tracks.loudness` mesuré par ffmpeg en tâche de fond (dix titres par minute), cible -16 LUFS, gain borné à [0,25 ; 1] et jamais amplifié, `audio.volume` = volume de l’utilisateur × gain, réglage `normalize_volume` vrai par défaut. Mesure réelle : deux titres à 12 dB d’écart passent à 5,8 dB, et la valeur appliquée est lue dans le navigateur (0,4898 et 1,0). **Interrupteur fait le 8 décembre** : Réglages › Lecture, « Volume égal d’un titre à l’autre », appliqué tout de suite au lecteur (`setNormalize`) et au serveur (vérifié dans les deux sens). Il ne s’affiche pas sur iPhone ni sur iPad, où Safari ignore le volume d’un média : un interrupteur sans effet serait une promesse fausse (mutation : sans la règle, il apparaît sur iPhone) | Mesurer le niveau intégré de chaque titre (ffmpeg, analyse sans ré-encodage), le stocker, et **niveler vers le bas** au rendu avec un interrupteur | M **L’interrupteur est dans Réglages › Lecture** (« Volume égal d’un titre à l’autre »), vérifié le 10 décembre 2026 dans le navigateur. |
| A11 | Adopter un fichier déjà présent | **Fait le 7 décembre, publié** (branche `roadmap/integration`) : `POST /api/library/adopt` et un bouton « Ajouter » par fichier dans la page Fichiers ; le fichier garde chemin, taille et date (mesurés) ; un lien vers un fichier déjà présent est écarté | Un bouton par fichier, ou une adoption de la sélection, qui crée la fiche sans déplacer le fichier | S |
| A12 | Corriger un album | **Fait le 7 décembre, publié** : le menu d’un album propose « Corriger l’album » ; une erreur (album déjà pris) reste dans la feuille, sous les champs, et la fiche se met à jour sans rechargement. **Serveur fait le 7 décembre, publié** : `PATCH /api/albums/<id>` (titre, artiste résolu, année ; les titres suivent l’artiste ; 409 si un album du même nom existe déjà pour cet artiste ; le fichier audio n’est pas touché). La feuille existe au niveau de l’album (`sheets.js`, entrée du menu d’un album) | La même feuille au niveau de l’album : nom, artiste, année, pochette. **Priorité basse** : ça ne gêne que si les tags d’origine sont faux | S |
| A13 | Décidé le 7 décembre : la file est commune à tous les appareils | Lancer un morceau sur l’iPhone déplace la lecture du Mac, et c’est voulu : on reprend où on s’est arrêté, sur l’appareil qu’on a sous la main | **Écrit le 7 décembre (0.4.1)** : la section Lecture dit que la file est commune aux appareils. **Écrit à l’écran** dans Réglages › Lecture (« Ta file d’attente est la même sur tous tes appareils »), et dans `docs/contrat.md` | S |
| C-48 | iPhone, écran verrouillé | **Fait le 10 décembre, publié en 0.4.15.** Écran allumé, l’enchaînement marchait déjà : c’est la règle d’iOS, qui refuse à une page en arrière-plan de démarrer un média. Le lecteur donne donc la main au titre suivant 0,45 s avant la fin, tant que l’élément joue encore. Prix assumé : la fin du morceau, ces 0,45 s, n’est pas entendue. Le saut d’avance d’iOS, qui borne à la fin du morceau quand il reste moins de dix secondes, est repéré au moment du saut : la main passe tout de suite au suivant au lieu de finir dans le mur. Les boutons de saut de l’écran verrouillé sont ceux d’iOS ; précédent et suivant n’y sont pas affichés pour une application web, et aucune PWA ne peut les y mettre. |

Et trois points hors périmètre, à dire une fois pour ne pas les redécouvrir : **CarPlay** et **Siri**
ne sont pas atteignables par une PWA ; **sans le Mac, seule la musique mise sur l’iPhone se joue**
(§13 : la recherche, les téléchargements et le reste de la bibliothèque attendent le Mac) ; **VoiceOver** fonctionne sur les pages mais n’a jamais été essayé à la voix. Si l’un
des trois compte un jour, il devient un chantier à part entière.

**Décisions du 10 décembre 2026, au soir, après l’essai sur l’iPhone.**

- **Pas de bouton qui ouvre le panneau sans glisser.** H4b gardait la piste ouverte ; Aurélien la
  ferme : sur cet écran, le glisser suffit. L’entrée « Ouvrir dans le panneau » des menus reste.
- **La file commune reste telle quelle, et la conséquence est assumée.** Si la fenêtre du Mac est
  ouverte pendant qu’un titre part sur le téléphone, le Mac ne le voit pas, et jouer sur le Mac
  écrase ensuite l’état du téléphone. On vit avec : ce n’est pas un défaut à corriger, c’est le prix
  d’un état de lecture sans compte. **À relire avant toute tentative de synchronisation entre
  appareils**, pour ne pas rouvrir la question par inadvertance.
- **La première section de l’accueil est Mix du jour.** Il veut mettre en avant ce qu’il y a de neuf
  et de vivant, pas ce qu’il a déjà écouté.
- **« Tes playlists » quitte l’accueil**, la barre latérale et la Bibliothèque tiennent déjà la liste.
- **Le bloc de la barre latérale s’appelle « Playlists et mix »**, parce que les mix personnels y
  figurent.
- **L’avis de mise à jour doit exister sur les deux écrans, et se rafraîchir.** Sur le Mac, l’avis de
  la barre latérale. Sur le téléphone, une icône dans la barre du haut de l’accueil, à gauche de
  Téléchargements, en couleur d’accent, et rien du tout quand il n’y a rien. Le contrôle ne reste plus
  une fois par jour : le serveur vérifie quand on le lui demande et le client redemande.
- **Le glisser d’un titre s’étend à toutes les listes**, pas seulement à la carte de Reprendre.
- **L’accueil suit la structure du §16** : Mix du jour en tête avec le Radar à droite de Découverte,
  Reprendre avec un peu de tout, Écoutés récemment pour les titres seuls, Mes mix et mes playlists
  ensemble en bas.
- **Le Radar quitte la barre latérale** et devient une tuile de Mix du jour, sous le nom « Radar de
  sorties ». Il garde sa route et sa page. La tuile n’apparaît que s’il y a des sorties.
- **Rien n’est corrigé tout de suite.** Ces relevés s’inscrivent, se priorisent, et se corrigent par
  lots, dans l’ordre du tableau K.

**Décisions du 16 décembre 2026.**

- **Un disque coupé en deux par un titre d’invité se répare, existant compris** (C-50, option A).
  Le titre rejoint l’album de l’artiste du disque, d’après la tracklist du catalogue, et garde son
  artiste ; aucun fichier ne bouge, l’album vidé disparaît. La réparation tourne une fois par jour et
  après chaque téléchargement.
- **Le récap de l’année (D12) n’est pas lancé pour l’instant.** Rien à faire tant qu’Aurélien ne le
  redemande pas.
- **Le mix quotidien puise dans toute la bibliothèque, trois titres au plus par artiste** (C-51). La
  part « discographies d’artistes aimés peu parcourues » de D9 prend tout artiste de la bibliothèque,
  puisque la bibliothèque, ce sont les titres aimés ; avant, elle exigeait qu’un titre de l’artiste ait
  déjà été écouté. Le plafond de trois par artiste est un choix d’implémentation, pris pour répondre à
  « c’est quasiment la même chose à chaque fois » ; il se lève d’un cran à la fois quand la
  bibliothèque compte trop peu d’artistes pour remplir trente titres. **Validé par Aurélien le même
  jour**, avec le principe qui le fonde : un artiste dont il a aimé des titres est un artiste qu’on
  peut lui proposer, écouté ou non (il remplit la bibliothèque plus vite qu’il ne l’écoute).
- **C-52 et C-53 validés par Aurélien** : la file s’arrête au premier refus de l’adresse, et une vidéo
  réservée aux adultes fait essayer une autre version. **Contourner la vérification d’âge avec son
  compte Google n’est pas retenu pour l’instant** : seule voie qui marche (les cookies d’un compte adulte
  vérifié passés à yt-dlp), elle expose ce compte à un blocage et casse quand la session tourne.
- **Rien de la liste d’idées du 6 décembre n’entre dans la 0.5** : enchaînement sans blanc (« ça marche
  déjà très bien »), session privée, recherche par champs, dossiers de playlists, import d’un lien Deezer
  sont écartés par Aurélien le 16 décembre.
- **La direction artistique est définitive** : celle de l’application telle qu’elle est le 16 décembre
  2026, pas la maquette d’origine. Toute retouche de design part de l’existant et de `DESIGN.md`.
- **La 0.5.0 est demandée par Aurélien le 16 décembre 2026**, comme version qu’on laisse tourner un
  moment. Les releases suivantes restent dans le train `0.5.x`.
- **« Nouveautés » reste dans l’ordre exact des likes**, du plus récent au plus ancien, même quand
  un album entier aimé d’un coup occupe la tête (décision du 10 décembre confirmée) : c’est la liste
  de ses derniers likes, rien d’autre, et elle ne se mélange pas. Ne pas confondre avec le Radar de
  sorties, qui suit les artistes aimés.
- **Les barres du logo sont blanches, décision d’Aurélien le 16 décembre 2026 au soir** (option A de
  `docs/design/icone-sombre/planche.png`). Raison : en mode sombre, iOS et macOS assombrissent le fond
  de l’icône et gardent la clarté du signe, et les barres noires y disparaissaient (1,1:1) ; une web app
  n’a qu’une image, aucune variante sombre n’est possible. Les barres blanches tiennent 13,8:1 en sombre,
  au prix d’un blanc doux sur le vert en clair (1,7:1). **Même soir, le blanc pur jugé trop vif : blanc cassé `#F2F2F2`** (choix d’Aurélien sur planche de six variantes, la tuile garde son vert ; contraste un peu plus bas en clair, accepté, nettement au-dessus de 10:1 en sombre). **Puis la tuile passe à `#1DB954`, l’ancien vert de Spotify** (choix d’Aurélien le même soir, sur une planche placée dans son vrai Dock entre Spotify et GeForce NOW) : le Dock de macOS éclaircissait `#1ed760` en vert menthe pâle, l’icône paraissait délavée à côté de ses voisines (barres à 1,5:1) ; en `#1DB954`, 2,0:1 en clair, proche de GeForce NOW (2,1:1), 12:1 en sombre. La tuile verte `#1ed760`, la géométrie et les
  proportions restent ; la marque de l’interface suit l’icône. Les options B (tuile noire) et C (liseré)
  sont écartées. Fait dans la même passe (ligne G7).

**Décision du 2 janvier 2027 : bouton cœur cliquable sur chaque ligne de morceau et retrait sans modale.** À la demande d’Aurélien, `TrackRow` affiche le bouton cœur (ou l’œil barré si le titre est masqué) directement dans `.end`, avant la durée et le bouton `⋯`, sur le même modèle que `AlbumRow`. Le badge statique sous le titre disparaît quand ce bouton est affiché (`showLike = true` par défaut) ; le mode d’ajout de titres à une playlist garde `showLike = false` pour laisser la place au bouton `+` / `✓`. Le retrait d’un like n’ouvre plus de fenêtre modale de confirmation : le titre est retiré immédiatement avec un toast non bloquant « Retiré de ta bibliothèque » et un bouton « Annuler ». Sur mobile (`<= 899 px`), la durée passe en ligne juste après le sous-titre (à gauche), le bouton `⋯` reste à gauche du cœur et le cœur se place tout à droite.

## 16. L’accueil : la structure arrêtée le 10 décembre

**Ce lot ne passe plus par Opus.** Le 10 décembre à 19 h 24, le fournisseur a répondu par une limite
de débit (repli détecté, run arrêté, cooldown 23 615 s). Aurélien a tranché : plus aucun Opus jusqu’à la
fin de semaine, tout part sur DeepSeek Flash. L’accueil est donc exécuté par un lot rapide, sur une
spécification écrite (structure, composants à réutiliser, mesures à rendre), et sa relecture visuelle
revient à l’orchestrateur sur les captures des deux tailles avant toute fusion.

Ce qu’Aurélien a tranché, après avoir lu les trois formes proposées. Il a retenu la première, en la
corrigeant sur trois points.

1. **Mix du jour**, en tête. C’est ce qu’il y a de vivant, il veut le voir d’abord. **Cinq tuiles** :
   Quotidien, Nouveautés, En boucle, Découverte, et **Radar de sorties** à droite, qui apparaît quand
   ton radar a quelque chose à dire.
2. **Reprendre**, « un peu de tout » : albums, playlists et mix personnels, du plus récent au plus
   ancien, chacun avec sa forme propre (pochette carrée, mosaïque, tuile colorée).
3. **Écoutés récemment**, les **titres seuls**, avec le contexte écrit dessous. **Retirée le
   10 décembre au soir, à la demande d’Aurélien** : il n’en veut pas. Reprendre porte donc tout ce qui
   a été écouté sauf les morceaux, et **aucun titre ne figure sur la page d’accueil** (`home.js` : la
   vue `RecentTracks` est supprimée, avec son import). Preuve : `qa_flow_home_v2.js` 61 contrôles et
   `qa_flow_accueil.js` 47, verts aux deux tailles, dont « aucun titre sur l’accueil ».
4. **Mes mix et mes playlists ensemble**, dans une seule section en bas.

Ce qui part : **Tes playlists** (la barre latérale les tient), **Albums écoutés récemment** (les
albums sont dans Reprendre avec leur vraie forme), et **la section Radar telle qu’elle est
aujourd’hui**, remplacée par la tuile de Mix du jour.

Écarté, et pourquoi : garder une seule rangée en différenciant par des détails de carte. Moins net,
et cela laissait l’album et le titre dans la même lecture, ce qu’il reprochait justement.

### Le Radar

Aurélien demande s’il faut encore une entrée « Radar » dans la barre latérale, puisque c’est un mix
comme les autres. **Non, et le raisonnement est le sien** : si le Radar devient une tuile de l’accueil,
l’entrée de la barre latérale le double, exactement comme « Tes playlists » doublait la liste des
playlists. Le Radar quitte donc la navigation, garde sa route et sa page de détail, et se rejoint par
sa tuile. Il se nomme **« Radar de sorties »** partout, ce qui dit ce qu’il contient : des disques
sortis chez les artistes suivis.

La tuile est **toujours visible, même sans sortie** : Aurélien l’a voulu ainsi après coup, pour voir
ses artistes suivis même quand rien ne paraît. Elle n’annonce alors aucun compte.

**La page du Radar, resserrée le 11 décembre 2026 (décision d’Aurélien), publiée en 0.4.24.** Une seule liste, celle des
sorties entrées dans le Radar, de la plus récente à la plus ancienne ; la section « Sorties repérées »
disparaît (elle doublait la liste en tuiles), et la section « Artistes aimés » gagne un bouton
« Voir la liste » qui ouvre la liste complète dans une feuille, avec le cœur de chaque artiste pour le
retirer du suivi. La pochette du Radar entre dans la famille des pochettes de mix : le mot RADAR en
haut, à la taille exacte des noms de mix (règle partagée, 23,4 cqw, mesurée à 80,18 px pour les deux
à 1 440 px), et les pochettes des sorties en bas à droite, à la taille et à l’écart de celles des
autres mix (22 px, 6 px de recouvrement), au lieu d’un grand carré en bas à gauche. Preuves : captures à 402 et
1 440 px de l’accueil et de la page, retrait d’un artiste exercé dans la feuille (2 → 1 puis remis à 2
côté serveur), zéro erreur JavaScript ; `tests/test_follows.py` vert, la liste étant triée par date
d’ajout décroissante dans `radar_view`. Limite : la feuille n’a été vue qu’avec deux artistes.

