# Le Mac muet, vu du client

Ce que l’écran fait quand le Mac ne répond plus, ce que la reprise couvre, et ce qu’elle ne couvre pas.
Mesuré le 7 décembre 2026 sur le serveur d’essai (port 8792, bibliothèque fictive), en tuant puis en
relançant le serveur sous un onglet déjà chargé.

## Le lien

`static/js/api.js` tient l’état du lien avec le Mac, au même endroit que les appels.

- Toute requête qui échoue le déclare muet. Une sonde `GET /api/health` le rétablit : toutes les 10 s
  quand il répond, toutes les 5 s quand il se tait, et tout de suite au retour au premier plan, quand
  le système signale une perte de réseau, ou quand un flux audio cale.
- Toute requête a un délai (15 s ; 60 s pour la recherche du catalogue, la sauvegarde, la mise à jour
  et Spotify, qui font travailler le Mac). Au-delà, la sonde tranche entre « lent » et « muet » : aucune
  requête ne suspend l’écran indéfiniment.
- Une écriture demandée pendant la coupure ne part pas : l’écran dit « Le Mac ne répond pas : rien n’a
  été enregistré. » Une requête partie dont la réponse n’arrive pas dit « ton changement n’est pas
  confirmé ». Un succès n’est jamais annoncé sans réponse du serveur.

`static/js/app.js` suit cet état : un bandeau d’une phrase quand le Mac se tait, et au retour la même
page qui relit ses données, la file intacte, la lecture reprise. Aucun rechargement.

## À la coupure

- La lecture est mise en pause au lieu d’être laissée au tampon. Sans cela, le morceau en cours finit
  sur une erreur, le lecteur saute les titres suivants un par un et enregistre une autre position
  d’écoute. Avec la pause, rien n’est sauté, la file ne bouge pas, et la position est gardée.
- Le bandeau prend la place d’un message d’erreur de vue. Les deux disent la même chose : le bandeau
  porte la phrase, la vue en erreur propose « Réessayer ».
- Ce qui est déjà à l’écran y reste : le tampon du morceau, les listes déjà chargées, les filtres et le
  défilement.

## Au retour

Le bandeau disparaît, la vue en erreur relit ses données sans geste, les playlists se rafraîchissent,
un toast court dit « Le Mac répond de nouveau. », et le morceau interrompu reprend à la seconde où il
s’est arrêté.

| Mesure | Résultat |
|---|---|
| Bandeau posé après la mort du serveur | 7,8 s (sonde de 10 s ; un geste ou un flux qui cale répond tout de suite) |
| Like cliqué pendant la coupure | refusé en 0,96 s, message « rien n’a été enregistré », cœur inchangé, rien en base |
| Page ouverte pendant la coupure | erreur expliquée, aucune ligne |
| Coupure tenue | 13,3 s |
| Bandeau retiré après le retour | 2,6 s |
| Vue repeuplée, sans geste | 2,6 s |
| Lecture reprise | 2,6 s, même morceau, 12,1 s avant et après |
| Rechargement de page | aucun (marqueur de session intact) |
| Erreurs JavaScript | aucune |

## Ce qui ne reprend pas

- Un envoi de fichier interrompu (import, pochette) n’est pas rejoué : l’écriture est refusée, il faut
  la refaire.
- Une lecture en pause le reste : rien ne repart tout seul si rien ne jouait avant la coupure.
- Une recherche lancée pendant la coupure n’est pas rejouée ; la requête est restée dans le champ.
- Le retour recharge la première page d’une liste longue (Bibliothèque) : le défilement est gardé, la
  pagination repart du début.
- Le démarrage à froid sans serveur dépend du service worker, qui sert la coquille depuis le cache.
  Non vérifié ici.

## Refaire la preuve

Serveur d’essai sur un port libre et un dossier jetable, la page chargée sur un album, la lecture
lancée, puis :

1. tuer le serveur (`lsof -ti tcp:8792 -sTCP:LISTEN | xargs kill`) ; le bandeau paraît, la lecture se
   met en pause, un like cliqué répond « rien n’a été enregistré » ;
2. ouvrir une autre page : elle affiche l’erreur, pas de contenu ;
3. attendre dix secondes, relancer le serveur ;
4. sans toucher à la page : le bandeau part, la page se remplit, le morceau reprend au même endroit.
