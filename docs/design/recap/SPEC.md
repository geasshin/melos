# Bilan annuel de Melos · spécification

Version cible du bilan, à programmer d’après cette page et la maquette `index.html` du même dossier (17 écrans, 5 états, la vue Mac). Captures WebKit dans `captures/` ; `captures/planche.png` montre tout le parcours d’un coup d’œil.

Ce document complète `docs/WRAPPED.md`, qui garde les règles de comptage (seuil d’écoute, découverte, obsession, série). Deux règles de `WRAPPED.md` changent avec ce bilan et devront y être reportées à l’intégration : la période annuelle (§ 2) et la liste des écrans (§ 4).

## Le parti pris

Le bilan raconte l’année comme une bande qu’on rembobine. Chaque mesure devient un trait : un jour, un artiste, un titre, une écoute. Le même motif revient d’écran en écran (le code-barres des jours, la bande des artistes, la grille des titres), ce qui donne au bilan une écriture propre sans rien ajouter au système « Bande ».

Une idée par écran : un chiffre en grand, une phrase qui le commente, un visuel qui le porte. Les phrases disent des fractions (« deux titres sur cinq »), des dates et des jours de la semaine plutôt que des pourcentages à virgule.

Le fil rouge : les trois couleurs de l’écran d’ouverture sont les encres des trois artistes de l’année. On l’apprend à l’écran 7.

## Parution

### Les dates

- Le bilan de l’année Y s’ouvre le **2 décembre de Y à 0 h**, heure locale du Mac.
- Il mesure les écoutes du **1er janvier de Y à 0 h** jusqu’au **2 décembre de Y à 0 h exclu**, donc le 1er décembre compris. Soit 335 jours, 336 les années bissextiles.
- Bornes SQL : `played_at >= 'Y-01-01' AND played_at < 'Y-12-02'`. `period.days_covered = (date(Y, 12, 2) - date(Y, 1, 1)).days`.
- Conséquence assumée : les écoutes du 2 au 31 décembre n’entrent dans aucun bilan annuel. Le bilan mensuel de décembre (`GET /api/stats?period=month`) les couvre toujours.

### L’année affichée

```
annee_affichee(aujourd_hui) =
    aujourd_hui.year       si aujourd_hui >= date(aujourd_hui.year, 12, 2)
    aujourd_hui.year - 1   sinon
```

Du 2 décembre 2027 au 1er décembre 2028, l’écran montre le bilan 2027. Le 2 décembre 2028, il passe au bilan 2028, et ainsi chaque année. Aucun bilan partiel de l’année en cours n’est montré.

Si l’année affichée n’a aucune écoute et qu’aucune année précédente n’en a non plus (cas réel de 2027 : Melos est né le 6 décembre 2026), l’écran est l’état C, « Ton premier bilan ».

### Le compte à rebours

Avant le 2 décembre, le premier écran du bilan affiché porte en pied une ligne discrète : « Bilan 2028 le 2 décembre, dans 23 jours » (état B). Règles :

- en jours seulement, jamais d’heures ni de secondes, et rien ne bouge ;
- « demain » la veille ;
- calculé par le serveur (`next.days_until`), jamais par le client : un iPhone en voyage dans un autre fuseau ne doit pas annoncer une autre date que le Mac.

### L’annonce, une seule fois

- Le serveur renvoie `announce: true` quand l’année affichée est l’année en cours (le bilan vient de s’ouvrir), qu’elle a au moins une écoute, et que le réglage `recap_announced_year` est inférieur à cette année.
- La PWA (iPhone et Mac) affiche alors un bandeau en haut de l’Accueil (état A) : « Ton bilan 2027 est prêt », « Du 1er janvier au 1er décembre », bouton « Ouvrir ».
- L’annonce est acquittée par `POST /api/recap/announced {year}` dès que l’utilisateur ouvre le bilan, ferme le bandeau, ou que le bandeau est resté visible huit secondes. Le réglage est stocké côté serveur (table `settings`) : l’annonce vue sur le Mac ne revient pas sur l’iPhone.
- Aucune notification système. La carte « Ton année » reste en tête de l’Accueil du 2 décembre au 31 janvier, puis le bilan se retrouve dans Bibliothèque et à la route `/bilan`.

### Figé une fois ouvert

Un souvenir ne se réécrit pas. Au premier calcul après l’ouverture (ou à la passe quotidienne du planificateur, `melos/scheduler.py`), le serveur écrit `<data_dir>/recap/<Y>.json` et le sert ensuite tel quel. Il ne le recalcule que si `schema` change (le code du bilan a évolué).

Ce gel protège aussi d’un défaut mesuré dans le code actuel : **les écoutes d’un titre supprimé disparaissent**. `plays.track_id` est déclaré `ON DELETE CASCADE` (`melos/db.py:86`), les clés étrangères sont actives (`melos/db.py:277`), et `models.delete_track` fait un `DELETE FROM tracks` (`melos/models.py:283`). La règle de `WRAPPED.md` § 5 (« titres supprimés : ils restent comptés ») n’est donc pas tenue aujourd’hui, et la rétention du radar (suppression à trente jours) efface elle aussi des écoutes. La correction de fond est une migration (garder la ligne d’écoute avec titre et artiste dénormalisés, ou passer en `ON DELETE SET NULL`) : elle touche des données personnelles et demande l’accord d’Aurélien.

### Fuseau

Tout se calcule en heure locale du Mac, celle que le serveur écrit dans `played_at` (ISO sans fuseau). L’ouverture, le compte à rebours et les journées se décident côté serveur. Le client ne fait aucun calcul de date.

### Archives

`years` liste les bilans ouverts qui ont au moins une écoute. Sous le dernier écran, un lien « Années précédentes » les propose. Un bilan d’archive se lit exactement comme le bilan courant.

## Niveaux et cas limites communs

| Situation | Règle | Écran |
|---|---|---|
| Aucune écoute dans la fenêtre, aucune année antérieure | `status: "waiting"`, `recap: null` | État C |
| Aucune écoute dans la fenêtre, une année antérieure existe | `level: "empty"` : un seul écran « Aucune écoute entre le 1er janvier et le 1er décembre 2028 » et la liste des années | variante de C |
| 1 à 49 écoutes | `level: "short"` : un seul écran, total, premier titre, premier artiste, bouton de la playlist | État D |
| 50 écoutes ou plus | `level: "full"` : le parcours, chaque écran sous sa propre condition | 01 à 17 |
| Première écoute de toute la base dans la fenêtre | `history.first_year: true` : l’écran 10 prend sa variante, l’écran 11 disparaît | État E |

Le seuil de 50 tient à ce qu’un classement de cinq sur moins de cinquante écoutes ne départage rien.

Règles qui valent partout :

- Un écran dont la condition n’est pas remplie disparaît ; les segments de progression comptent les écrans réellement montrés. Jamais d’écran vide, jamais de classement troué.
- Genre inconnu : un artiste peut être une femme, un homme, un groupe. Aucune phrase n’accorde un adjectif ou un participe avec l’artiste (« présente », « découverte », « revenue » sont exclus). Les phrases de la maquette respectent déjà cette contrainte.
- Élision : « de » devient « d’ » devant une voyelle ou un h muet (« d’Hélène Marais »). Les noms à h aspiré sont rares ; une liste d’exceptions suffit.
- Noms longs : la taille se réduit jusqu’à tenir, jamais de coupure ni de points de suspension (fonction `fitAll` de la maquette, minimum 18 px).
- Pochette absente : le repli dessiné de `recap.js` (`Visuel`, la bande sur l’encre du nom).
- Nombres : espace fine des milliers (U+202F). Sofia Sans Extra Condensed lui donne une chasse quasi nulle : dans les grands chiffres, la maquette dessine l’espace (`span.th` de 0,16 em).
- Fractions en mots : fraction simple la plus proche parmi les dénominateurs 2, 3, 4, 5, 8 et 10 ; « près de » quand la valeur est en dessous de plus de 1,5 point, « plus de » au-dessus. Accord du verbe au numérateur (« une écoute sur huit est sortie », « deux écoutes sur cinq sont sorties »). Fonction `fraction()` de la maquette.

## La bande de l’année

`band = [encre(top.artists[0]), encre(top.artists[1]), encre(top.artists[2])]`, où `encre` est `bandFor(name).lead` de `static/js/fmt.js`. Si deux de ces artistes ont la même encre, le second prend la suivante libre dans l’ordre des six encres, comme `mixes._day_hues` pour les mix du jour ; la même encre décalée sert à l’écran 7. Moins de trois artistes : on complète dans l’ordre des encres. Calcul côté client, aucun champ serveur.

La bande identifie quelque chose (les trois artistes), ce qui la garde dans les règles de `DESIGN.md`.

## Les écrans

Chaque écran indique : ce qu’il raconte, ses données (`existant` = déjà dans `stats.summary`, `à ajouter` = voir la liste serveur), ses règles, ses cas limites, son mouvement. Les phrases de la maquette ont été relues par le rédacteur (Sonnet 5.5). Écrites par la session sans cette relecture, à repasser avant intégration : les formulations finales des écrans 7, 11 et 14 et de l’état E, et toutes les phrases de cas limites de cette page (« Tout s’est joué le 9 mars. », « Elle court encore. », etc.).

### 01 · Ouverture

- Raconte : l’année, sa fenêtre, une promesse (« Retiens ces trois couleurs. Tu sauras bientôt d’où elles viennent. »).
- Données : `period.year`, `period.from`, `period.to`, `period.days_covered`, `totals.plays` (existants, bornes à changer), `top.artists[0..2].name` pour la bande.
- Règles : la bande court d’un bord à l’autre de l’écran.
- Cas limites : moins de trois artistes, la phrase sur les couleurs disparaît et la bande garde ses trois encres.
- Mouvement : les trois traits s’étirent de gauche à droite (280 ms, décalage de 60 ms), l’année monte de sous son masque.

### 02 · Ton temps

- Raconte : le volume, en minutes puis en durée continue (« plus de dix jours de musique sans une pause »), et la forme de l’année : un trait par jour, sa hauteur pour les minutes.
- Données : `totals.minutes` (existant) ; `days[]` et `peak_day` (à ajouter).
- Règles : durée continue en jours entiers (« plus de N jours ») à partir de deux jours, sinon en heures. Le plus grand jour est marqué et daté avec son jour de la semaine. Décembre n’a pas d’étiquette de mois (un seul jour mesuré).
- Cas limites : égalité de plus grand jour, le plus récent.
- Mouvement : le code-barres se dévoile de gauche à droite.

### 03 · Devine

- Raconte : un jeu avant la réponse. Quatre titres du top, dans le désordre : lequel as-tu le plus écouté ?
- Données : `top.tracks[0..3]` (existant).
- Règles : ordre mélangé de façon déterministe (graine = l’année), pour qu’un rechargement ne change pas la question. Au choix, la bonne pochette se cercle de craie, les autres s’atténuent, le verdict s’écrit (« Bien vu. » ou « Raté : c’était « Après minuit ». »), et l’appui suivant avance.
- Cas limites : moins de quatre titres, ou égalité d’écoutes entre le premier et le deuxième : l’écran disparaît et l’écran 4 s’ouvre sans verdict.
- Mouvement : aucun à l’arrivée ; 120 ms au choix.

### 04 · Ton titre

- Raconte : le verdict, puis le titre, son nombre d’écoutes, la première et la dernière de l’année, le temps total.
- Données : `top.tracks[0]` (existant) ; `first_played_at`, `last_played_at` dans la fenêtre (à ajouter).
- Règles : surtitre « Bien vu. Ton titre de l’année » ou « Ton titre de l’année » selon le quiz. Durée au format `hm` (« 6 h 35 »).
- Cas limites : première et dernière écoute le même jour, « Tout s’est joué le 9 mars. ».
- Mouvement : la pochette descend de son masque.

### 05 · Face A

- Raconte : les cinq titres comme le dos d’une jaquette ; la phrase dit combien sont des découvertes de l’année.
- Données : `top.tracks[0..4]` (existant) ; `top.tracks[].is_new` (à ajouter).
- Règles : `is_new` = première écoute de toute la base dans la fenêtre. Point menthe (rôle « nouveau ») devant le titre.
- Cas limites : aucune découverte, « Les cinq étaient déjà là avant janvier. » ; toutes, « Les cinq, tu ne les connaissais pas en janvier. » ; moins de cinq titres, la liste raccourcit et la phrase suit (« sur trois »).
- Mouvement : les rangées se dévoilent de gauche à droite, à 40 ms d’écart.

### 06 · Ton artiste

- Raconte : l’artiste de l’année, en aplat de sa propre encre, et la mesure qui compte : combien de jours il a été là.
- Données : `top.artists[0]` (existant) ; `days`, `days_mask`, `share` (à ajouter).
- Règles : fond = `bandFor(name).lead`, texte `--ink-inv` (craie sur cobalt). `days_mask` = un caractère par jour de la fenêtre, `1` si au moins une écoute de l’artiste. `share` = écoutes de l’artiste / écoutes totales, dite en fraction.
- Cas limites : sur cobalt, le contraste craie est de 4,15:1 ; les notes passent à 19 px semi-gras (texte large au sens WCAG) au lieu de 13 px.
- Mouvement : le nom monte de sous son masque.

### 07 · Tes cinq artistes

- Raconte : le classement, la taille de chaque nom suit ses écoutes, chacun dans son encre. La bande revient : « Ta bande a pris les couleurs de tes trois premiers. »
- Données : `top.artists[0..4]` (existant), `bandFor`.
- Règles : `taille = 30 + 44 × écoutes / écoutes du premier` px, réduite pour tenir. Nombre d’écoutes à droite, chiffres tabulaires.
- Cas limites : nom en cobalt sur graphite, 4,02:1, acceptable parce que le nom fait au moins 30 px.
- Mouvement : les noms se dévoilent de gauche à droite, 40 ms d’écart.

### 08 · Ton noyau

- Raconte : une mesure de goût que les totaux ne donnent pas : combien d’artistes font la moitié de l’écoute. « La moitié de ton année tient en huit artistes. L’autre se partage entre 206 artistes. »
- Données : `artist_curve[]`, `concentration.half` (à ajouter).
- Règles : `half` = plus petit k tel que la somme des k premiers artistes (écoutes) atteint la moitié des écoutes. Visuel : une bande pleine largeur, un trait par artiste, largeur proportionnelle aux écoutes ; le noyau en craie et pleine hauteur, les autres en `--ink-3` et en poussière basse ; repère « la moitié » au milieu.
- Cas limites : moins de dix artistes dans l’année, l’écran disparaît. `half` = 1 : « La moitié de ton année tient en un seul artiste. »
- Mouvement : la bande se dévoile de gauche à droite.

### 09 · Tes chapitres

- Raconte : l’artiste de chaque mois, les mois consécutifs fusionnés en un chapitre, et le plus long règne.
- Données : `shapes.monthly_artists` (existant).
- Règles : janvier à novembre seulement (décembre n’a qu’un jour mesuré ; ses écoutes restent dans tous les totaux). Bloc à l’encre de l’artiste, hauteur proportionnelle au nombre de mois. La phrase nomme le plus long règne s’il dure au moins deux mois, et ajoute « Retour en octobre. » si l’artiste revient plus tard.
- Cas limites : mois sans écoute, bloc `--raised` « aucune écoute » ; moins de trois mois écoutés, l’écran disparaît ; aucun règne de deux mois, « Onze mois, onze artistes différents. » (nombre réel).
- Mouvement : la colonne se déroule de haut en bas.

### 10 · Ce qui était nouveau

- Raconte : la part de découvertes, en fraction, et quand elles sont arrivées : un carré par titre écouté, dans l’ordre de sa première écoute de l’année, menthe si c’était une première fois.
- Données : `discoveries.tracks`, `totals.tracks` (existants) ; `discoveries.share`, `discoveries.order_mask` (à ajouter).
- Règles : part = titres découverts / titres distincts de l’année (règle actuelle de `recap.js`, rendue explicite côté serveur). Grille de 36 colonnes ; au-delà de 1 500 titres, un carré vaut plusieurs titres et la légende le dit.
- Cas limites : `history.first_year`, variante de l’état E (grille entièrement menthe, « Tout », la part se mesurera l’an prochain).
- Mouvement : la grille se remplit de haut en bas.

### 11 · Ta révélation

- Raconte : l’artiste découvert dans l’année qui a le plus tourné ensuite, le jour et le titre de la première écoute, puis le compte depuis.
- Données : `discoveries.revelation` (existant) ; `first_played_at`, `first_track`, `rank` (à ajouter).
- Règles : candidat = artiste dont la première écoute de toute la base est dans la fenêtre ; on garde celui qui a le plus d’écoutes, au moins dix. Aplat de son encre. Durée « en neuf mois » arrondie au mois le plus proche, de la première écoute au 2 décembre.
- Cas limites : révélation = artiste de l’année, la phrase change : « En janvier, ton artiste de l’année n’avait encore jamais joué dans Melos. » et l’écran 6 garde la vedette. Aucun candidat, ou première année, l’écran disparaît.
- Mouvement : la pochette descend de son masque.

### 12 · Ta série

- Raconte : la plus longue suite de jours avec au moins une écoute, placée sur l’année, avec le jour où elle a cassé.
- Données : `totals.longest_streak`, `totals.days` (existants) ; `streak.longest {days, from, to, broke_on}`, `days[]` (à ajouter).
- Règles : jours d’écoute en `--line-2`, la série en craie, accolade datée au-dessus. « Elle s’est arrêtée un mercredi » = jour de `broke_on`. La série en cours (`totals.streak`) n’apparaît pas : le bilan est figé.
- Cas limites : série plus courte que trois jours, l’écran disparaît ; série qui atteint le 1er décembre, « Elle court encore. » ; égalité, la plus récente.
- Mouvement : la bande se dévoile de gauche à droite.

### 13 · En boucle

- Raconte : l’obsession la plus forte, racontée comme une journée : un trait par écoute, regroupés par moment. « Trois fois le matin, onze fois le soir. » Puis les deux suivantes en liste.
- Données : `obsessions[0..2]` (existant) ; `obsessions[].times` (à ajouter).
- Règles : aplat à l’encre de l’artiste. Groupes : écoutes à moins de trente minutes d’intervalle. Moments : nuit avant 6 h, matin avant 12 h, après-midi avant 18 h, soir ensuite.
- Cas limites : aucune obsession, l’écran disparaît ; une seule, pas de liste.
- Mouvement : les traits apparaissent un à un, de bas en haut, 40 ms d’écart.

### 14 · Ton heure

- Raconte : l’heure de pointe en grand, la part de la tranche la plus forte en cadran, et une note sur la semaine.
- Données : `shapes.hours` (existant) ; `shapes.weekdays` (à ajouter).
- Règles : quatre tranches (nuit 0 à 6 h, matin 6 à 12 h, après-midi 12 à 18 h, soir 18 à 24 h) ; la phrase et le cadran retiennent la plus forte. Note de semaine : rapport du jour le plus fort au plus faible ; 1,25 à 1,9, « plus que » ; 1,9 à 2,5, « deux fois plus » ; au-delà, « trois fois plus » ; sous 1,25, « Ta semaine est régulière, aucun jour ne domine. »
- Cas limites : égalité d’heure de pointe, la plus tardive.
- Mouvement : l’heure monte de sous son masque ; le cadran est fixe.

### 15 · L’âge de ta musique

- Raconte : l’âge médian de ce que tu écoutes, et la part de sorties de l’année. Nostalgie ou actualité, en un chiffre.
- Données : `eras` (à ajouter).
- Règles : année de sortie = `tracks.year`, sinon `albums.year`, pondérée par les écoutes. Médiane = première année où le cumul atteint la moitié des écoutes datées ; « La moitié de tes écoutes date de 2011 ou d’avant. ». Barres de 1978 à l’année, médiane en craie, l’année en menthe.
- Cas limites : moins de 60 % des écoutes datées, ou moins de 50 écoutes datées, l’écran disparaît. Limite connue : une réédition porte parfois l’année du remaster ; on l’accepte, la médiane y est peu sensible.
- Mouvement : les barres se dévoilent de gauche à droite.

### 16 · À garder

- Raconte : le souvenir, le top cent figé en playlist, sous la jaquette de l’année (aplat de la première encre, bande au tiers bas, comme les mix).
- Données : `POST /api/stats/playlist` (existant) ; `playlist_preview {tracks, seconds}` (à ajouter).
- Règles : déjà créée, le bouton devient « Ouvrir la playlist ».
- Cas limites : moins de cent titres, le nombre réel (« Tes 37 titres de 2027 »).
- Mouvement : la jaquette descend de son masque.

### 17 · Ton affiche

- Raconte : l’image à partager : minutes, cinq artistes, cinq titres, quatre mesures de goût (nouveau, série, heure, âge), le code-barres des jours et la bande.
- Données : tout ce qui précède.
- Règles : voir « Partage ». Une mesure absente (écran masqué) sort de la ligne des quatre.
- Mouvement : l’affiche descend de son masque.

## API

```
GET  /api/recap                 → état de parution + bilan de l’année affichée
GET  /api/recap/<year>          → bilan d’une année ouverte (archives) ; 404 si l’année n’est pas encore ouverte
POST /api/recap/announced {year} → acquitte l’annonce ; 204
POST /api/stats/playlist {year}  → inchangé
```

`GET /api/stats?period=year` reste pour l’année civile complète et le mensuel ; le bilan passe par `/api/recap`, qui seul connaît la fenêtre au 2 décembre.

Forme de `GET /api/recap` (valeurs de la maquette) :

```json
{
  "status": "open",
  "today": "2027-12-02",
  "year": 2027,
  "years": [2027],
  "announce": true,
  "next": { "year": 2028, "opens_at": "2028-12-02", "days_until": 366 },
  "recap": {
    "schema": 2,
    "level": "full",
    "period": { "kind": "year", "year": 2027, "from": "2027-01-01", "to": "2027-12-02",
                "days_covered": 335, "opens_at": "2027-12-02" },
    "history": { "first_play_at": "2026-12-14", "first_year": false },
    "totals": { "minutes": 15640, "plays": 4812, "artists": 214, "tracks": 1236, "albums": 388,
                "days": 301, "longest_streak": 38, "likes": 0 },
    "days": [53, 62, 76, 33, 12, 0, 63],
    "peak_day": { "date": "2027-07-17", "minutes": 372 },
    "streak": { "longest": { "days": 38, "from": "2027-07-04", "to": "2027-08-10", "broke_on": "2027-08-11" } },
    "top": {
      "artists": [{ "id": 1, "name": "Lune Basse", "plays": 612, "minutes": 2479, "image": null, "cover": "…",
                    "days": 187, "share": 0.127, "days_mask": "0110…" }],
      "tracks": [{ "id": 9, "title": "Après minuit", "artist": "Lune Basse", "plays": 94, "minutes": 395,
                   "first_played_at": "2027-05-02", "last_played_at": "2027-11-30", "is_new": true }]
    },
    "artist_curve": [612, 431, 356, 298, 247, 231, 198, 174, 113],
    "concentration": { "half": 8, "artists": 214 },
    "shapes": { "months": [], "hours": [], "weekdays": [2204, 1486, 1907, 1704, 1959, 3269, 3111],
                "monthly_artists": [] },
    "discoveries": { "tracks": 507, "share": 0.41, "order_mask": "0001…",
                     "revelation": { "id": 6, "name": "Tamsin Vale", "plays": 231, "rank": 6, "cover": "…",
                                     "first_played_at": "2027-03-12",
                                     "first_track": { "id": 31, "title": "Satellite" } } },
    "obsessions": [{ "id": 12, "title": "Verre trempé", "artist": "Hélène Marais", "day": "2027-03-09",
                     "plays": 14, "times": ["08:12", "08:15", "08:19", "21:03"] }],
    "eras": { "known_share": 0.86, "median_year": 2011, "current_share": 0.123,
              "by_year": { "1978": 26, "2011": 114, "2027": 507 },
              "oldest": { "id": 77, "title": "Rue des Martyrs", "artist": "Les Pierres Bleues", "year": 1978 } },
    "playlist_preview": { "tracks": 100, "seconds": 24720 }
  }
}
```

`status` vaut `waiting` quand aucune année n’a encore ouvert (état C) ; `recap` est alors `null` et `next` donne la date d’ouverture. `weekdays` commence au lundi. `days` a `days_covered` valeurs entières (minutes arrondies). Les masques sont des chaînes de `0` et `1` : 335 caractères pour un artiste, un par titre distinct pour `order_mask`. Poids mesuré sur la maquette : environ 5 Ko de données utiles, 30 Ko au plus avec 2 000 artistes.

## Ce qu’il faut ajouter côté serveur

1. Fenêtre de parution : `recap_window(year)` (bornes au 2 décembre), `shown_year(today)`, routes `GET /api/recap`, `GET /api/recap/<year>`, `POST /api/recap/announced`, réglage `recap_announced_year`.
2. `level` et `history {first_play_at, first_year}`.
3. `days[]` (minutes par jour) et `peak_day`.
4. `streak.longest {days, from, to, broke_on}` (extension de `_streaks`).
5. `top.tracks[]` : `first_played_at`, `last_played_at`, `is_new`.
6. `top.artists[]` : `days`, `days_mask`, `share`.
7. `artist_curve` et `concentration.half`.
8. `discoveries` : `share`, `order_mask`, et pour `revelation` : `first_played_at`, `first_track`, `rank`, seuil de dix écoutes.
9. `obsessions[].times`.
10. `shapes.weekdays` (minutes par jour de la semaine, lundi en premier).
11. `eras {known_share, median_year, current_share, by_year, oldest}`.
12. `playlist_preview {tracks, seconds}`.
13. Instantané `<data_dir>/recap/<year>.json` avec `schema`, écrit à l’ouverture.
14. À trancher avec Aurélien : garder les écoutes d’un titre supprimé (migration de `plays`).

Chaque ajout suit la règle de `WRAPPED.md` § 6 : un test à chiffres écrits à la main, et une mutation qui le fait tomber. Cas à couvrir en plus de ceux de `WRAPPED.md` : écoute du 1er décembre à 23 h 59 comptée, du 2 décembre à 0 h 00 exclue ; année bissextile (336 jours) ; `shown_year` le 1er et le 2 décembre ; annonce acquittée une fois puis plus jamais ; égalités de plus grand jour et de série.

## Partage

- Chaque écran a son bouton « Partager » (sauf le quiz) : image 1080 × 1920 au format story ; l’affiche (écran 17) sort en 1080 × 1350.
- L’image se dessine côté page en SVG, puis passe dans un canevas et en PNG. Pas de capture d’écran, pas de dépendance. La police condensée doit être chargée avant de dessiner (`document.fonts.load('900 40px "Melos Cond"')`).
- `navigator.share({ files })` si disponible ; sinon, sur Mac, le fichier s’enregistre (comportement actuel de `recap.js`).
- Le dessin de `poster()` dans `recap.js` est remplacé, ses dégradés et ses bandes obliques sortent du système.

## Navigation et mouvement

- Appui sur le tiers gauche : écran précédent ; ailleurs : suivant. Balayage vers le bas : fermer. Clavier : flèches, espace, Échap. Sur Mac, deux flèches visibles de part et d’autre de l’écran (vue « Sur Mac » de la maquette).
- **Coupe franche** d’un écran au suivant : aucun fondu, aucun glissement.
- Une seule entrée par écran : une révélation par masque (`clip-path`) de gauche à droite ou de haut en bas, ou un texte qui monte de sous son masque. 280 ms, courbe `--ease`, décalages de 40 à 60 ms pour les listes. Jamais d’opacité animée, de compteur qui défile, de rebond ou de parallaxe.
- Pas d’avance automatique.
- Pas de musique dans le bilan : la lecture en cours continue derrière, le lecteur reste le seul `<audio>`.

## Accessibilité

Contrastes mesurés (WCAG 2.x) avec les jetons :

| Paire | Rapport | Usage |
|---|---|---|
| `--ink` sur `--bg` | 16,7:1 | textes principaux |
| `--ink-2` sur `--bg` | 7,9:1 | phrases secondaires |
| `--ink-3` sur `--bg` | 5,3:1 | étiquettes, indices |
| `--ink-inv` sur soleil, glacier, menthe | 12,1, 11,3, 10,0:1 | aplats |
| `--ink-inv` sur fuchsia, vermillon | 6,2, 6,1:1 | aplats |
| `--ink` sur cobalt | 4,15:1 | aplat cobalt : texte de 19 px semi-gras au minimum |
| cobalt sur `--bg` | 4,0:1 | noms d’artistes de 30 px et plus seulement |
| `--line-2` sur `--bg` | 1,7:1 | contexte des graphiques, jamais porteur seul d’une information |

- Chaque graphique est `aria-hidden` ; sa donnée est dans la phrase de l’écran, qui sert d’alternative. Chaque écran est une région dont le nom est son surtitre.
- Mouvement réduit (`prefers-reduced-motion: reduce`) : toutes les entrées sont coupées, l’écran arrive dans son état final. Vérifié dans WebKit (animation `none`, aucun `clip-path` résiduel).
- Le quiz est fait de vrais boutons ; le verdict est annoncé (`aria-live="polite"`). Échap ferme et rend le focus au déclencheur. Cibles tactiles de 40 px au moins.

## Performance

- Aucune dépendance. Une vue (`static/js/views/recap.js`, cible inférieure à 25 Ko de source) et ses règles dans `melos.css`, avec les jetons existants. La police est déjà servie par l’app.
- Tous les visuels sont des SVG générés : environ 2 300 éléments au pire (grille de 1 236 titres, trois code-barres de 335 traits), sans effet mesurable dans WebKit.
- Réponse servie depuis l’instantané une fois l’année ouverte ; premier calcul visé sous 200 ms pour 50 000 écoutes.
- Pochettes chargées paresseusement par `/api/image`, jamais bloquantes.

## Écarté, et pourquoi

- Album de l’année : décision d’Aurélien.
- Fondu enchaîné, transitions animées entre écrans, compteurs qui défilent, confettis : décision d’Aurélien, et ils rallongent sans rien dire.
- Avance automatique minutée : on lit à son rythme, et un minuteur pose un problème d’accessibilité (WCAG 2.2.2).
- Extraits musicaux joués pendant le bilan : couperaient la lecture en cours et demanderaient un second élément audio, contraire à l’invariant du lecteur.
- Profil nommé façon Wrapped (« Le Nomade ») : une étiquette inventée ne se vérifie pas ; le bilan garde des mesures.
- « Top 1 % des fans », comparaison avec d’autres : aucune donnée extérieure, et Melos reste local.
- Genres : la base n’en a pas.
- Taux de zap : non mesurable (`WRAPPED.md` § 2).
- Bilan en direct avant le 2 décembre : l’attente fait partie du rendez-vous, et un bilan partiel se comparerait mal.
- Notification système : demanderait un service de push ; l’annonce dans l’application suffit. Une notification native de l’app macOS reste possible plus tard.
- Phrases rédigées par un modèle : les phrases sont des gabarits à règles, déterministes et testables.

## La maquette

- Fichier unique, 135 Ko, police embarquée en base64, aucune requête réseau. S’ouvre par double clic ; « Lancer le bilan » ou un appui sur un écran ouvre le lecteur plein écran.
- Données fictives, générées pour 2027 et cohérentes : 4 812 écoutes, 15 640 minutes, 301 jours d’écoute, série de 38 jours, plus grand jour le samedi 17 juillet (372 minutes), noyau de 8 artistes sur 214, 507 découvertes sur 1 236 titres. Les totaux, la série, le plus grand jour, le noyau, la part de découvertes, l’heure de pointe et la médiane sont recalculés dans la page à partir des mêmes données (`window.__recap`).
- Vérifiée dans WebKit à 390 × 844 (`deviceScaleFactor` 2) et à 1440 × 900 : aucune erreur JavaScript, aucun débordement de page ni d’écran, aucun texte tronqué, lecteur testé au clavier (ouverture, avance, quiz, Échap), mouvement réduit vérifié.
- Non vérifié : l’ouverture sur un vrai iPhone et le rendu du partage en PNG, qui n’est pas dans la maquette.
