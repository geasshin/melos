# Trois directions pour Melos

Chaque direction tient sur une page : principes, palette, typographie, risque, et deux écrans d’iPhone rendus en HTML (accueil et lecture en cours). Les données sont fictives, les pochettes générées.

| Direction | Fichier | Capture | Statut |
|---|---|---|---|
| A · Bande : graphite froid, bandes de trois encres par collection | `direction-a-bande.html` | `direction-a-bande.png` | retenue, construite dans toute l’app |
| B · Label : noir de vinyle, étiquettes rondes, disque qui sort de la pochette | `direction-b-label.html` | `direction-b-label.png` | maquette gardée |
| C · Ligne : émail clair, encre marine, mix et file d’attente en lignes de métro | `direction-c-ligne.html` | `direction-c-ligne.png` | maquette gardée |

Ouvrir une maquette : `python3 -m http.server 8790 --bind 127.0.0.1` dans ce dossier, puis http://127.0.0.1:8790/direction-b-label.html (le navigateur refuse les polices locales en `file://`).

Pourquoi A : la scène qui compte est l’iPhone le soir, souvent écran verrouillé, donc un fond sombre ; la bande s’étend à tous les composants sans métaphore à entretenir ; la parenté avec Sylloge (fond neutre et froid, capitales condensées pour les titres) reste lisible, avec la couleur en plus. B tombe dans l’image la plus attendue d’une app musicale et ses ronds coûtent de la place sur un petit écran ; C éblouit dans le noir et sa métaphore du métro, poussée trop loin, devient un costume.

Changer de direction : voir la fin de `DESIGN.md`. Les couleurs, polices et rayons passent par les jetons de `static/css/melos.css`, la bande par `bandFor()` dans `static/js/fmt.js`.
