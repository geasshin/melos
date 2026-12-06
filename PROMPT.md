Projet Melos, dossier ~/Documents/Hermes/melos. Tu tournes en goal mode :
la mission va jusqu’à l’application finie, pas jusqu’à une première ébauche.
Ne me rends pas la main tant qu’il reste du travail que tu peux faire toi-même.
Ne me demande pas de GO à chaque étape : les seules actions qui exigent mon
accord sont celles listées dans INTERDIT.

Le projet s’appelle Melos, et ce nom est figé : ne le rebaptise pas, ni dans
l’application, ni dans les documents, ni dans le nom des dossiers.

Avant tout, lis docs/00-cadrage.md en entier. Il contient les décisions déjà
prises, les contraintes mesurées et les pièges connus. Applique-les, sauf ce que
la section suivante t’autorise à rouvrir.

CE QUE TU AS, ET CE QUE TU PEUX CHANGER
Tu démarres avec deux choses : cette note de cadrage, et un dossier vide que tu
remplis. Rien d’autre n’existe, aucune ligne de code n’a survécu au chantier
précédent.
Le cadrage est ta base, pas ta limite. Lis-le en entier, puis réanalyse-le :
architecture, pile technique, schéma de données, découpage, ergonomie, design.
Si une décision te paraît fausse, fragile, ou moins bonne qu’une autre, remplace-la.
Dis ce que tu remplaces et pourquoi, et écris la nouvelle décision dans le cadrage
avec sa preuve, pour que la session suivante ne la défasse pas.
Trois choses ne se rouvrent pas : les contraintes mesurées (iOS ne lit pas l’Opus
de YouTube, le téléchargement part d’une adresse domestique, le stockage hors
ligne d’une PWA est plafonné), la liste INTERDIT, et mes décisions de produit
(le nom Melos, aucun abonnement, aucune publicité).
Si une mesure te contredit, refais la mesure avant de trancher.
Le design, le front-end, l’architecture, la logique et l’expérience utilisateur
sont ton travail. Ne me demande pas de choisir à ta place : prends la décision
la plus solide, tiens-la jusqu’au bout, et assume-la dans ta livraison.

Si le cadrage te manque, pose-moi toutes tes questions en une seule fois au
début. Ensuite, avance seul avec l’hypothèse la plus raisonnable, et note-la.

À LIVRER, tout le périmètre :
1. Bibliothèque : import d’un dossier, métadonnées, pochettes, tri par titre,
   artiste, album.
2. Recherche : catalogue YouTube Music, choix du bon résultat (durée, artiste,
   canal Topic, rejet de live, cover, remix), téléchargement en m4a/AAC par
   yt-dlp, ajout à la bibliothèque, lecture immédiate, sans import manuel.
3. Lecteur : audio HTML, API Media Session, écran verrouillé iOS, file
   d’attente, suivant, précédent, aléatoire, répétition, volume, progression.
4. Playlists : création, renommage, ajout, retrait, réordonnancement.
5. Mix quotidiens : au moins trois, générés par affinité artiste et récence,
   renouvelés chaque jour.
6. Artistes et albums : pages dédiées, discographie, lecture d’un album entier.
7. Suivi d’artiste : bouton suivre, nouveautés détectées par l’API Deezer,
   pré-téléchargement dans une playlist radar, suppression du fichier après
   trente jours sans like.
8. Likes : le like garde, son retrait propose la suppression.
9. PWA : manifeste, icône, installable, plein écran, reprise de la dernière
   lecture.
10. Réglages : dossier musique, espace utilisé, mise à jour de yt-dlp.
11. Import Spotify : coller le lien d’une playlist, choisir les morceaux, les
   télécharger par la même recherche YouTube Music. Le chemin par fichier CSV
   doit fonctionner même sans identifiants Spotify.
12. Application macOS : une vraie app avec icône, Dock et DMG, qui démarre le
   même serveur. La PWA de l’iPhone reste servie par ce processus, sans second
   backend et sans divergence entre les deux.

DIRECTION ARTISTIQUE
Minimaliste et un peu futuriste, comme l’app Sylloge, avec davantage de
couleur. Propose-moi trois directions courtes, une page chacune, avec quelques
principes, une palette et un aperçu réel : capture d’écran ou mini-maquette
HTML. Choisis la plus solide, construis toute l’app dessus, et garde les deux
autres en maquettes pour que je puisse trancher après coup sans tout refaire.
Vérifie le rendu réel dans un navigateur, mobile d’abord, et corrige ce qui ne
tient pas. L’ergonomie s’inspire de Spotify sur la densité et la vitesse, un
appui pour jouer, recherche immédiate, sans copier ses couleurs.

DOCUMENTS DE SUIVI, OBLIGATOIRES
Crée et tiens à jour, à la racine du projet : un AGENTS.md qui dit le périmètre,
l’état, les commandes et les conventions ; un README.md qui dit comment lancer
et utiliser l’app ; un DESIGN.md qui fige la direction artistique (palette,
typo, espacements, états) ; et un document d’état qui liste ce qui marche, ce
qui ne marche pas, et ce qu’il me reste à faire à la main. Ajoute tout autre
document que tu juges nécessaire au suivi. Ces documents font partie du
livrable, pas de la décoration.

SOUS-AGENTS
Tu peux t’appuyer en permanence sur cinq à six sous-agents en parallèle quand
le travail s’y prête, tous sur deepseek-v4.1-flash via le provider opencode-go.
Donne à chacun un fichier ou un module propriétaire pour éviter les collisions,
et garde pour toi les décisions de conception, l’architecture et la revue.

TECHNIQUE
App locale servie par le Mac, SQLite, dossier musique, un seul processus.
Serveur qui répond correctement aux requêtes Range. Téléchargement sur le Mac
uniquement. Pas de dépendance lourde sans nécessité. Ne touche à aucun autre
dossier du workspace.

INTERDIT
Aucun déploiement, aucun envoi, aucun achat, aucune publication, aucune action
sur un service externe.

TU T’ARRÊTES QUAND
L’app démarre par une commande, les douze points fonctionnent, le rendu a été
vérifié dans un navigateur, et les tests que tu peux lancer passent. Ce qui
reste à faire par un humain doit se limiter à : installer Tailscale sur le Mac
et l’iPhone, installer la PWA sur mon téléphone, et arbitrer la direction
artistique parmi les trois proposées, l’app tournant déjà sur celle que tu as
retenue.

LIVRAISON
Comment lancer, l’adresse locale, ce qui marche, ce qui ne marche pas, ce qu’il
me reste à faire à la main, et une preuve réelle : une commande, un test, une
capture.
