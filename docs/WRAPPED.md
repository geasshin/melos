# Récapitulatif Melos

> **9 décembre 2026, décision H6** : le bilan de l’année et celui du mois ont quitté l’interface. Le
> calcul (`melos/stats.py`, `GET /api/stats`) reste servi ; les vues `recap.js` et `month.js` et leur
> feuille `bilan.css` dorment dans `docs/wrapped/`, ni chargées ni servies, pour le récap de décembre
> (D12). Les chemins `static/js/views/recap.js` cités plus bas désignent leur ancienne place.

> **État au 6 décembre 2026** : première version construite, arbitrée et mesurée. Éléments retenus par
> Aurélien : minutes, artiste et titre de l’année, révélation quand elle ne répète pas l’artiste de
> l’année, habitudes (part de découvertes et série), mois, un artiste par mois, heures, obsessions,
> playlist souvenir. **Albums de l’année écartés.** Le partage en image reste un prototype : la
> version finale sera dessinée sur un modèle plus fort, pas ici. `melos/stats.py` calcule le
> bilan, `GET /api/stats` le sert, `POST /api/stats/playlist` crée la playlist souvenir, la vue
> `static/js/views/recap.js` affiche huit cartes et le partage produit un vrai PNG de 1080 × 1350.
> 12 tests à chiffres écrits à la main, dont une mutation vérifiée sur la règle de découverte.
> Captures : `docs/captures/recap-iphone-haut.png`, `recap-iphone-graphes.png`, `recap-iphone-bas.png`,
> `recap-partage.png`.

Le bilan d’écoute, mensuel et annuel. L’ambition est celle d’un Wrapped : des chiffres justes, une
mise en scène soignée, et des mesures qui disent vraiment quelque chose sur les goûts. Pas un écran
de totaux.

Ce document fixe les calculs et les écrans avant le code, pour que la donnée soit vérifiable et que
la mise en scène ne décide pas des règles.

---

## 1. Ce qu’on a déjà

La table `plays` enregistre chaque écoute : `track_id`, `played_at` (ISO, heure locale du serveur),
`seconds` (durée écoutée), `completed` (booléen). Les titres portent `play_count` et
`last_played_at`, les likes sont dans `tracks.liked`, les artistes et albums sont normalisés.

Ce qui manque et qu’il faudra ajouter si les écrans le réclament : le contexte de l’écoute (album,
playlist, mix, radio), la source (bibliothèque ou découverte), et le genre. Le contexte se stocke au
moment de la lecture, pas après coup : une écoute ne se reconstitue pas.

---

## 2. Règles de calcul

Elles sont écrites ici parce qu’un chiffre faux dans un bilan ne se voit pas, et qu’il fait perdre
confiance dans tout le reste.

- **Une écoute compte** si `seconds ≥ 30` ou si `seconds ≥ 50 %` de la durée du titre, et si
  `completed` vaut vrai. Les aperçus de trois secondes et les zaps ne comptent pas.
- **Temps d’écoute** = somme de `seconds` des écoutes retenues, jamais la durée des titres.
- **Découverte** = premier `played_at` de ce titre dans la période, et aucun `played_at` antérieur
  dans toute la base.
- **Obsession** = titre écouté au moins cinq fois dans une même journée locale.
- **Série** = jours consécutifs avec au moins une écoute retenue. La série en cours se termine à
  hier, pas aujourd’hui, sinon elle paraît cassée chaque matin.
- **Zap** : abandonné, et c'est une correction de cette spécification. Le client n'envoie une ligne
  que lorsque le seuil est atteint : un titre zappé n'écrit rien, donc le taux d'abandon ne se
  calcule pas. L'ajouter supposerait un second événement côté client, pour un chiffre de peu
  d'intérêt. Retiré du bilan.
- **Fuseau** : tout est calculé en heure locale du serveur, comme la journée des mix quotidiens.
- **Période annuelle** : du 1er janvier au 31 décembre. Une année incomplète est annoncée comme
  telle, avec le nombre de jours couverts, pour ne pas comparer six semaines à douze mois.

---

## 3. Les mesures

Trois familles, de la plus factuelle à la plus parlante.

**Les totaux.** Minutes écoutées, nombre d’écoutes, artistes distincts, titres distincts, albums
distincts, jours avec écoute, série la plus longue.

**Les classements.** Cinq artistes, cinq titres, cinq albums, avec le nombre d’écoutes et le temps.
Plus la révélation de l’année : l’artiste découvert cette année qui a ensuite le plus tourné.

**Les formes.** Ce qui distingue une année d’une autre :

- la carte des mois, douze barres, avec le mois le plus dense mis en avant ;
- l’heure de la journée la plus écoutée, et le contraste matin et soir ;
- la semaine contre le week-end, en parts ;
- la part de découvertes dans le total : curieux ou fidèle ;
- le taux de zap, dit sans jugement ;
- les obsessions : jusqu’à trois titres écoutés en boucle, avec leur date ;
- les artistes de chaque mois, un par mois, pour la frise de l’année.

**La playlist.** Les cent titres les plus écoutés de l’année, créés en une playlist figée, nommée
« 2026 ». Figée veut dire qu’elle ne bouge plus une fois créée : un souvenir ne se réécrit pas.

---

## 4. Les écrans

Six à huit cartes plein écran, une idée par carte, navigation par tap et par balayage. Chaque carte
tient seule : on doit pouvoir en partager une sans le reste.

1. **Ouverture** : l’année, les minutes, le nombre de titres différents. Une seule animation, sobre.
2. **Ton artiste** : le premier, sa pochette en grand, le nombre d’écoutes, le mois où tu l’as le
   plus écouté.
3. **Ton titre** : le premier, avec le nombre d’écoutes et la date de la première.
4. **Ta révélation** : l’artiste découvert cette année, avec la date de la découverte.
5. **Ton année en douze barres** : les mois, le pic, le creux.
6. **Tes heures** : la journée en chaleur, l’heure forte, le contraste semaine et week-end.
7. **Tes obsessions** : jusqu’à trois titres, avec la journée où ils ont tourné en boucle.
8. **Ta playlist** : le bouton qui crée « 2026 » à partir du top cent.

Chaque carte porte un bouton **Partager** : elle est dessinée en SVG côté page, convertie en PNG
dans un canevas, puis passée à `navigator.share`. Sur Mac, le même bouton enregistre le fichier. Pas
de dépendance nouvelle, pas de capture d’écran.

**Soin.** Une animation par carte, coupée si `prefers-reduced-motion`. Contrastes vérifiés sur les
deux thèmes. Aucun chiffre sans son libellé. Aucune image distante bloquante : les pochettes
manquantes ont un repli dessiné.

---

## 5. Ce que ça donne côté serveur

```
GET /api/stats?period=year&year=2026   → chiffres, classements, formes
GET /api/stats?period=month&month=2026-11
POST /api/stats/playlist {year}        → crée la playlist « 2026 » si elle n’existe pas
```

Réponse unique, calculée en SQL et assemblée en Python, mise en cache par période tant que la table
des écoutes n’a pas changé (compteur de version). Aucun calcul à l’affichage d’une carte : la page
reçoit tout d’un coup.

Cas limites à couvrir par des tests :

- bibliothèque vide, aucune écoute : réponse valide, écrans vides avec un texte, pas d’erreur ;
- moins de dix titres : les classements sont plus courts, jamais troués ;
- année en cours : période partielle annoncée ;
- une seule journée d’écoute : série de un, taux de zap calculé quand même ;
- fuseau : une écoute à 23 h 50 reste le bon jour ;
- titres supprimés de la bibliothèque : ils restent comptés dans le bilan de l’année.

---

## 6. Preuve attendue

Un jeu d’écoutes synthétique et écrit à la main, dont les résultats sont calculés à la main dans le
test : 3 artistes, 6 titres, des écoutes réparties sur 4 jours, deux zaps, une obsession à 5 écoutes.
Le test vérifie chaque total, chaque classement et chaque forme. Une mutation (retirer le seuil de 30
secondes) doit faire tomber au moins un test.

C’est ce test, et pas une capture, qui prouve que le bilan dit vrai.
