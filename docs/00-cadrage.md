# Melos : note de cadrage

6 décembre 2026. Nom retenu : Melos, le chant en grec. Le chantier s’est ouvert le 6 décembre et Melos 1.0.0 est construit dans ce dossier : ce qui marche et ce qui reste est dans `docs/ETAT.md`. Cette note garde les envies, les décisions prises, les mesures et les arbitrages ; les décisions du chantier, avec leurs preuves, sont dans la section qui suit.

## Chantier du 6 décembre 2026 : décisions remplacées ou ajoutées

Chaque ligne dit ce qui change, pourquoi, et la preuve. Une session suivante ne les défait pas sans refaire la mesure.

1. **Import Spotify : le lien public passe en premier.** La page publique `open.spotify.com/embed/playlist/<id>` contient la liste des titres (titre, artistes, durée) sans aucun compte. Mesuré le 6 décembre : 50 titres sur 50 pour une playlist de 50, 100 pour une playlist de 150. Ordre retenu : l’API si des identifiants sont enregistrés (liste complète, album, ISRC), sinon la page publique (100 premiers titres, et l’app le dit), et le CSV toujours. Remplace « par l’API Spotify d’abord ».
2. **ffmpeg devient facultatif.** Sans ffmpeg, yt-dlp écrit un m4a « DASH » fragmenté. `avconvert -p PresetPassthrough`, livré avec macOS, le remet en m4a standard sans réencoder : 2 s pour un titre de 2 min, codec et débit identiques. Preuve : `tests/test_core.py::test_remux_fragmented`. ffmpeg reste utilisé quand il est trouvé, il est plus rapide.
3. **yt-dlp d’abord sans moteur JavaScript.** yt-dlp 2026.12.06 sort la piste AAC 140 sans moteur JavaScript en 2 s (client visionos), contre 8 s avec Node. Melos essaie sans, puis réessaie avec Node ou Deno s’ils existent.
4. **Port 8642, pas 8765.** L’iPhone a pu garder un service worker de Sillon sur `http://<ip>:8765` ; une nouvelle origine évite qu’il serve l’ancienne coque.
5. **Python embarqué dans l’app macOS.** L’app contient son propre CPython 3.13 et ses dépendances : rien à installer. Remplace l’installeur `.command` du premier chantier, qui exigeait Python 3.11 sur le Mac.
6. **Une seule bibliothèque pour la CLI et l’app.** Données dans `~/Library/Application Support/Melos`, musique dans `~/Music/Melos`, pour `./run.sh` comme pour l’app. Remplace le `data/` du projet, qui faisait deux bibliothèques.
7. **Mise à jour de yt-dlp sans pip.** Le wheel PyPI, vérifié par sha256, est posé dans `data/pylib`, qui passe devant le paquet embarqué. Effet à la relance : l’interface dit « Relancer Melos » et sait relancer le serveur. Vérification automatique chaque semaine.
8. **Interface sans étape de build.** Preact et htm vendorisés (17 Ko), modules ES servis tels quels par le serveur Python : ni Node ni bundler dans la chaîne.
9. **Hors ligne : seulement en contexte sécurisé.** Un service worker exige localhost ou HTTPS. Sur l’iPhone en HTTP par le Wi-Fi ou Tailscale, la PWA s’installe et joue, mais n’a pas de coque hors ligne. Mesuré dans WebKit : sur localhost, la coque s’ouvre hors ligne avec le bandeau « Le Mac ne répond pas ». `tailscale serve` (HTTPS) l’activerait sur l’iPhone, plus tard.
10. **Numéro de piste et année dans la file de téléchargements.** Un album téléchargé depuis la discographie arrive dans l’ordre, en `NN - Titre.m4a`, avec l’année de l’album.
11. **Une encre par mix du jour.** Deux mix d’un même jour ne partagent jamais la même couleur.
12. **Direction artistique : « Bande » retenue.** Les trois directions sont dans `docs/design/`, la retenue est décrite dans `DESIGN.md`.

Mesures de livraison : 199 tests sans réseau ; un appui sur un résultat du catalogue joue le titre en 2,6 s (téléchargement compris) ; import CSV de trois titres en 14 s ; voir `docs/ETAT.md`.

## Reprise du 6 décembre 2026

Le premier chantier, construit sous le nom Sillon du 4 au 5 décembre, a été supprimé à la demande d’Aurélien : dossier, dépôt GitHub, captures, application macOS. Rien ne subsiste sur le disque.

Ce qui n’est pas perdu : ses mesures et ses pièges sont écrits dans le skill `melos-app` (invariants du serveur, format m4a, tags mutagen, Range 206, pièges d’interface, procédure de build macOS). Ce skill ne décrit aucune application en service ; il vaut comme mémoire technique, pas comme mode d’emploi.

Le banc audio a disparu avec le reste. Ses résultats restent écrits plus bas, et ils sont la raison pour laquelle la lecture iOS n’est plus un risque.

Machine re-mesurée le 6 décembre : macOS 27.0, 142 Go libres, batterie à 106 cycles et 95 % de capacité, condition normale. Tailscale n’est toujours pas installé sur le Mac.

Deux documents, deux métiers. `PROMPT.md`, à la racine du projet, porte l’ordre de mission à coller en goal mode : ce qui doit être livré, quand s’arrêter, ce qui est interdit. Cette note-ci porte les décisions, les mesures et les pièges. Le prompt commande, la note explique.

## L’intention

Un Spotify à usage unique : la musique d’Aurélien, pas le catalogue du monde. Une app installée sur l’iPhone comme une PWA, sans passer par un store, avec sa propre direction artistique, qui télécharge un titre à la demande et le garde.

## Décisions acquises

Ces points ne se rediscutent plus, sauf si une mesure les contredit.

1. **Périmètre** : la bibliothèque d’Aurélien seulement, pas de catalogue universel.
2. **Hôte** : le MacBook Pro, avec le téléchargement sur son adresse domestique. Aucun VPS dans la chaîne de téléchargement.
3. **Accès distant** : Tailscale, gratuit en usage personnel. Il est installé sur l’iPhone mais pas sur le Mac, vérifié le 6 décembre 2026 : à faire au moment du chantier.
4. **Base** : SQLite, un fichier, sauvegarde par copie.
5. **Client** : PWA installée sur l’iPhone, aucun store, aucun compte développeur Apple.
6. **Lecture** : élément audio HTML et API Media Session, testés et validés le 4 décembre. Si une mise à jour d’iOS cassait ce fonctionnement, la coque native iOS reste le plan de secours, sans compte payant : certificat gratuit de sept jours, trois applications actives, renouvellement automatique par SideStore.
7. **Source** : catalogue YouTube Music pour trouver le morceau, yt-dlp pour l’audio.
8. **Aucun agent IA dans la boucle** : recherche, score et téléchargement sont des règles déterministes.
9. **Aucun import manuel** : on cherche dans l’app, on clique, ça joue.
10. **Nom** : Melos. L’agent ne rebaptise pas le projet, comme cela s’est produit au premier chantier.
11. **Source audio** : YouTube Music seule au départ. Soulseek est écarté, à rouvrir seulement si un album manque.
12. **Pas de mini-serveur** : le Mac seul. L’app est muette quand il dort, et c’est accepté.
13. **Livraison** : une PWA pour l’iPhone et une vraie application macOS avec icône et DMG, servies par le même processus. Pas deux applications.
14. **Design** : trois directions neuves proposées au démarrage, l’une retenue, les deux autres gardées en maquettes. Le système Sillon du premier chantier n’est pas repris.
15. **Aucun abonnement, aucune publicité, aucune monétisation.**

## Le périmètre livrable

Il n’est pas recopié ici : il vit dans `PROMPT.md`, à la racine du projet, avec ses douze points, ses conditions d’arrêt et son interdit. Les treize demandes du 4 décembre y sont toutes reprises et tranchées, et les deux ajouts du 6 décembre aussi.

Cette note ne garde que ce qui éclaire une décision : pourquoi le Mac plutôt qu’un VPS, quel format tient sur iOS, quels pièges ont déjà été payés.

## Les cinq questions posées

### Faut-il un serveur ?

Oui, un programme serveur : il sert les fichiers, gère la bibliothèque, répond aux requêtes du téléphone. Mais « serveur » ne veut pas dire « machine louée ». Un Mac qui exécute ce programme est un serveur.

### Faut-il un VPS ?

Non, et un VPS est le pire endroit pour la partie délicate. YouTube bloque en priorité les adresses d’hébergeurs (OVH, Hetzner, AWS) : yt-dlp y tombe sur « Sign in to confirm you’re not a bot », et les cookies n’y changent presque rien, un jeton de preuve non plus. Sur une connexion domestique, la même commande passe. Le téléchargement doit donc tourner à la maison.

### Le Mac allumé suffit-il pour écouter de loin ?

Oui. Tailscale relie le Mac et l’iPhone en réseau privé chiffré, sans ouvrir de port sur la box, sans domaine, sans certificat. Le forfait personnel est gratuit : 6 personnes, appareils illimités, usage non commercial.

La limite est physique. Quand le Mac dort ou que le capot est fermé sur batterie, il ne sert plus rien. Sur secteur, Amphetamine sait maintenir l’éveil capot fermé, au prix d’un réglage à installer et de cas imparfaits selon les versions de macOS. Reste le cas où la machine est éteinte ou en déplacement : l’app est muette.

État mesuré sur la machine le 4 décembre 2026, revérifié le 6 (106 cycles, 95 %) : 104 cycles, capacité maximale 95 %, charge bloquée à 80 % sur secteur par le réglage Charge Limit de macOS, et aucune mise en veille système sur secteur (l’écran s’éteint au bout de dix minutes). Le Mac est donc déjà configuré comme un serveur. Le seul cas non couvert reste le capot fermé, qui endort la machine quel que soit le réglage, sauf outil dédié.

Ce qui use vraiment un portable laissé allumé, dans l’ordre : la charge à 100 % en permanence, la chaleur, les cycles de batterie, et l’usure du SSD. À 80 % de charge, au repos et sur secteur, les quatre sont négligeables. Les risques restants sont extérieurs à la machine : une coupure de courant, une mise à jour de macOS qui redémarre, et la poussière dans les ventilateurs au bout de quelques années.

### Une base SQL, et laquelle ?

Oui, mais SQLite suffit. Un seul utilisateur, un seul fichier, sauvegarde par copie. PostgreSQL ou Supabase n’apportent rien ici et ajoutent un service à maintenir.

### La qualité maximale, c’est quoi ?

Le plafond de YouTube tourne autour de 160 kbit/s en Opus, 128 en AAC. Opus est ici un format de compression audio libre, adopté en 2012 et utilisé par YouTube, WhatsApp ou Discord, sans aucun rapport avec le modèle de langage du même nom. Un outil qui annonce du MP3 320 ré-encode vers le haut : le fichier est plus gros, pas meilleur. Pour comparaison, le Spotify gratuit diffuse 160 kbit/s en application et 128 sur le web, donc YouTube fait jeu égal avec ce qu’il écoute aujourd’hui. Le Premium à 320 et le sans perte sont au-dessus. Pour du vrai sans perte, la source est ailleurs : Soulseek via slskd, ou l’achat chez Bandcamp ou Qobuz.

Le bon design : une interface de source unique dans l’app, YouTube par défaut, Soulseek en second quand un album compte vraiment. Le reste de l’application ne sait pas d’où vient le fichier.

**Contrainte de format, découverte au test.** iOS ne lit pas l’Opus de YouTube dans son conteneur d’origine. Le téléchargeur doit donc récupérer la piste AAC ou convertir en m4a avant de ranger le fichier. Le banc d’essai a justement tourné en AAC, ce qui a évité de confondre un problème de format avec un problème d’arrière-plan.

## Le montage que je recommande

Le Mac est le serveur. Une seule application, cinq morceaux :

```
iPhone (PWA installée)
   │  Tailscale, réseau privé chiffré, gratuit
   ▼
MacBook Pro
 ├── app web + API        une commande, écoute sur un port local
 ├── SQLite                bibliothèque, playlists, écoutes, file de téléchargements
 ├── musique/              fichiers m4a (AAC) ou FLAC, un dossier par artiste
 ├── worker                yt-dlp + ffmpeg, un travail à la fois
 └── sauvegarde            copie locale quotidienne, R2 plus tard si besoin
```

Pourquoi là et pas ailleurs :

- le téléchargement part d’une adresse domestique, la seule où yt-dlp est fiable ;
- aucun serveur à louer, coût zéro ;
- un seul utilisateur, donc aucune architecture distribuée : une base fichier, un processus, Docker même pas nécessaire ;
- la bibliothèque reste lisible et copiable sans l’app : des fichiers et des tags, pas un format propriétaire.

Décision de conception à prendre dès le premier jour : les fichiers restent sur le disque, désignés par leur chemin absolu, derrière un petit module de stockage. Un déplacement vers un autre disque, ou vers R2 un jour, devient alors un changement de configuration et non une réécriture. Inutile d’aller plus loin tant que le Mac suffit.

## Les quatre options

| Option | App servie par | Téléchargement | Écoute quand le Mac dort | Coût | Mise en place |
|---|---|---|---|---|---|
| Mac seul, Tailscale | le Mac | le Mac, adresse domestique | non | 0 € | une soirée |
| Mac et mini-serveur maison | le mini-serveur | le mini-serveur, adresse domestique | oui | 150 € environ, une fois | un week-end |
| VPS et R2 | le VPS | le Mac à la maison | oui | 4 à 10 € par mois, plus le stockage | deux week-ends |
| Tout cloud | Vercel | impossible en ligne : le Mac pousse les fichiers | oui | gratuit au début, puis à l’usage | deux week-ends |

Décision du 6 décembre : première ligne, le Mac seul. Les trois autres restent écrites pour mémoire.

La deuxième ligne était la vraie réponse à « est-ce qu’il faut un VPS ». Un Raspberry Pi 5 avec un SSD coûte le prix d’un an et demi de VPS, garde une adresse domestique, et ne facture rien au mois. Pour un usage unique, c’est meilleur sur les trois critères.

Ce que je ne ferais pas : lancer yt-dlp sur un VPS. C’est le chemin le plus court vers un mur de vérification, et il faudrait y ajouter un proxy résidentiel payant pour le contourner.

## La qualité, en chiffres

| Format | Poids par morceau de 3 min 30 | 1 000 morceaux | 5 000 morceaux |
|---|---|---|---|
| Opus 160, le plafond YouTube | 4,1 Mo | 4 Go | 20 Go |
| FLAC 16 bits, vraie perte nulle | 28 Mo | 27 Go | 137 Go |

Le disque du Mac a 142 Go libres (mesuré le 6 décembre), soit environ 35 000 morceaux en Opus ou 5 200 en FLAC. Le stockage n’est pas le sujet.

Chez Cloudflare R2, 10 Go sont offerts chaque mois, puis 0,015 $ par Go et par mois, sans frais de sortie. Une bibliothèque de 2 500 morceaux en Opus tient dans le gratuit, 50 Go de FLAC coûtent 0,60 $ par mois.

## Trouver le bon morceau

C’est le vrai travail, et c’est lui qui décide si l’app ressemble à Spotify ou à un dossier. Trois règles suffisent.

Chercher dans le catalogue YouTube Music, pas dans YouTube. ytmusicapi renvoie des chansons avec artiste, album et durée, là où une recherche YouTube brute rend des vidéos de toute nature.

Noter chaque candidat. Durée à trois secondes près de la référence Deezer ou MusicBrainz, nom d’artiste présent, titre normalisé (accents, « feat. », parenthèses). Préférer le canal « Topic », qui correspond aux fichiers déposés par les labels, et la version d’album.

Écarter d’office les mots qui trahissent une autre version : live, cover, remix, karaoké, sped up, nightcore, 8D, réaction, instrumental sauf demande explicite.

Quand le meilleur score reste bas, l’app affiche les trois candidats avec leur pochette et demande un appui. C’est le seul moment où l’utilisateur intervient, et il faut qu’il reste rare. L’import manuel d’un fichier téléchargé ailleurs n’existe pas dans ce parcours : on cherche, on clique, ça joue.

## Importer une playlist Spotify

Décidé le 6 décembre. La bibliothèque démarre vide, mais l’app doit savoir reprendre une playlist Spotify choisie : on colle son lien, on coche les morceaux à garder, et chacun passe par la même recherche YouTube Music que le reste. Aucun fichier n’entre sans passer par le choix du bon résultat.

Deux chemins, et le second doit toujours marcher. Par l’API Spotify d’abord : une application développeur gratuite, ses deux identifiants dans la configuration, et la playlist se lit par son identifiant. Par fichier ensuite : un export CSV de la playlist (titre, artiste, album, code ISRC), déposé dans l’app. Ce second chemin ne dépend d’aucun compte et sert de secours le jour où l’API ferme un endpoint ou refuse l’accès, ce qui arrive régulièrement aux applications récentes.

L’ISRC est la clé fiable quand l’export le contient : il désigne l’enregistrement exact, là où un titre et un artiste laissent place à l’ambiguïté. À vérifier au chantier : si l’API refuse la lecture des morceaux avec les identifiants d’une application récente, on bascule sur le fichier et l’app le dit clairement.

## Résultat du test audio, 4 décembre 2026

Banc d’essai sur l’iPhone réel, PWA installée depuis l’écran d’accueil, fichier AAC de douze minutes servi par le Mac en Wi-Fi local. Le banc a été supprimé avec le premier chantier ; la mesure reste.

- la lecture continue écran verrouillé, plus de deux minutes, sans coupure ;
- le JavaScript n’est pas suspendu : les battements reçus par le serveur montrent la position qui avance (1,5 s, 2,9 s, 12,9 s, 22,9 s, 41,6 s) alors que la page est déclarée cachée ;
- l’écran verrouillé affiche pochette, titre, avance et recul, et la pause puis la reprise depuis l’écran verrouillé sont enregistrées côté serveur ;
- l’iPhone tourne sur iOS 26 ou 27, donc les régressions signalées ne le touchent pas dans cette configuration. Le navigateur annonce « iPhone OS 18_7 » : depuis iOS 26, Safari gèle volontairement ce champ, et seule la partie Version/ donne la vraie version.

Conclusion : la chaîne « élément audio HTML + API Media Session » est validée, y compris sur la version d’iOS qui posait problème aux autres. Restent à couvrir dans la vraie app le mode économie d’énergie, le passage automatique au morceau suivant écran verrouillé, et l’accès en 4G par Tailscale.

## Les pièges mesurés

- **L’adresse IP décide de tout.** Les plages d’hébergeurs sont notées comme suspectes par YouTube. Un jeton de preuve ne contourne pas ce blocage, et les cookies non plus quand l’adresse est déjà grillée. Sur connexion domestique, la même commande fonctionne. Source : documentation et rapports publics de 2026 sur yt-dlp.
- **L’audio en arrière-plan sur iPhone était le risque principal. Il est levé.** L’API Web Audio ne joue pas écran verrouillé dans une PWA, un élément audio HTML avec l’API Media Session fonctionne, commandes comprises. Mesuré sur l’iPhone d’Aurélien le 4 décembre, malgré les régressions signalées sur iOS 26. À refaire après chaque mise à jour majeure d’iOS.
- **yt-dlp casse régulièrement.** YouTube change, l’outil suit avec quelques jours de retard. Prévoir une mise à jour automatique et un message clair dans l’app quand le téléchargement échoue.
- **Le stockage hors ligne d’une PWA est plafonné et révocable.** On ne promet pas une bibliothèque entière téléchargée sur le téléphone ; au mieux une sélection, quelques centaines de morceaux.
- **Le droit.** Télécharger l’audio d’une vidéo YouTube contourne ses conditions d’utilisation. C’est un usage privé, non distribué, mais il reste juridiquement gris. À assumer en connaissance de cause, sans en faire un produit.

## Script ou agent

Un script. Chercher un titre et lancer un téléchargement est une suite d’étapes déterministes : recherche, choix du meilleur résultat, extraction, conversion, tags. Un modèle de langage y ajoute du coût, de la latence et de l’imprévisibilité pour aucun gain. Le seul endroit où il pourrait servir est le choix du bon résultat quand plusieurs versions portent le même nom (live, remaster, reprise) ; une règle de score sur la durée, l’artiste et le nombre de vues fait ce travail sans modèle.

Même logique pour les mix quotidiens : un score d’affinité par artiste, pondéré par la récence et les passages, suffit. Aucun appel payant.

## Le suivi des artistes

Deezer expose une API publique sans clé qui donne les albums d’un artiste avec leur date de sortie, plafonnée à 50 requêtes par 5 secondes. Un travail nocturne interroge les artistes suivis, repère les nouveautés, pré-télécharge et remplit la playlist radar. Un morceau non aimé au bout de trente jours voit son fichier supprimé. Rien à payer, rien à modéliser.

## Ce qu’on ne sait pas encore

Le volume réel de la bibliothèque, donc le temps que prendra le premier import. Il décide de l’effort à mettre sur la recherche de masse : une playlist de cent morceaux et une de deux mille ne demandent pas le même traitement.

La direction artistique. Rien n’en est repris du premier chantier : elle se choisit sur trois propositions, et c’est ce qui prendra le plus de temps à obtenir juste.

Le comportement réel de l’API Spotify pour la lecture d’une playlist, qui décide si l’import se fait par lien ou par fichier.

## Première tranche, le jour où on ouvre le chantier

Le risque audio est levé, la tranche commence donc directement par le socle : bibliothèque locale, recherche, téléchargement d’un titre, lecture, playlist. Pas de mix, pas de suivi d’artiste, et le soin porté aux écrans attend que cette boucle tourne sur son téléphone : les trois directions sont esquissées dès le départ, leur application à toute l’app vient après.

Ordre de construction proposé : le serveur et la bibliothèque avec une page brute, puis la recherche et le téléchargement, puis le lecteur. Le design vient quand la boucle tient.

Le prompt de lancement demande tout le périmètre en une fois. Cet ordre est donc celui de la construction, pas une limite de livraison.

Trois choses se vérifient pendant cette tranche, parce qu’un banc d’essai ne les mesure pas : le passage automatique au morceau suivant écran verrouillé, le comportement en mode économie d’énergie, et l’accès en 4G par Tailscale.

## Questions ouvertes

Aucune avant le lancement : les deux questions du 4 décembre sont tranchées (le Mac seul, YouTube seul). Les suivantes se poseront à l’usage, une fois l’app installée sur le téléphone.
