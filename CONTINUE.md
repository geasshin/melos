# Reprise du lot « le Mac s'endort pendant la lecture » (A4)

Brief d'origine : `~/.hermes/profiles/promethee/briefs/melos-chain/REVEIL.md`. Il fait foi pour les
règles, les interdits, les ports (8860 à 8869) et les preuves attendues.

## Ce qui s'est passé

Lancé le 8 décembre à 17:01 sur Opus 5.5, seul. À 17:30:20 la limite de débit Anthropic est tombée
(remise à zéro annoncée dans 3 h 40) : le garde a arrêté le run au premier repli, six secondes plus
tard. La session ne s'est pas réveillée ensuite (contrôlé dans `agent.log` : aucun appel après 17:23,
plus aucune ligne de la session). **Aurélien doit poser un reset**, ne repars pas sans son signal.

## Ce qui est acquis, et n'est pas commité au moment de la coupure

- `scripts/qa_sleep.py` (144 lignes) : le relais d'essai. Il endort le vrai serveur par `SIGSTOP` /
  `SIGCONT` (un Mac endormi ne refuse pas, il ne répond plus), bride l'audio par
  `/__qa/rate?bps=N`, et expose `/__qa/sleep?s=`, `/__qa/wake`, `/__qa/state`. Écrit, utilisé pour les
  six essais ci-dessous.
- `scripts/qa_flow_sleep.js` (187 lignes) : le parcours, écrit, réglages en tête (moteur, cas, durée).
- **Aucune ligne de code de Melos n'a été modifiée.** Aucun commit sur `lot/reveil`.

## Les six essais déjà faits (Chromium `c` et WebKit `w`, iPhone 402 × 874)

Résultats dans `~/.hermes/profiles/promethee/cache/scratch/reveil/runs/*.txt`, résumés par `sum.py` du
même dossier. Tous « ok » (les seuls contrôles écrits à ce stade portent sur l'installation de l'essai :
album entier sur l'appareil, même document, aucune erreur JavaScript ; **aucune assertion n'existe
encore sur le comportement lui-même**).

| cas | pendant le sommeil | au réveil | fin |
|---|---|---|---|
| morceau diffusé, 30 s (c) | joue 12,3 s puis se met en pause à 12,5 s | son 0,02 s après le réveil, position 15,4 s | continue, 45,4 s |
| morceau diffusé, 180 s (c) | joue 12,5 s puis pause | son 0,00 s, position 15,5 s | continue, 45,4 s |
| morceau entier, 30 s (c) | enchaîne deux titres (18,9 s + 11,1 s) | son 0,09 s avant le repère, « Cartographie » 10,6 s | continue, « Marée lente » |
| frontière, 30 s (c) | « Après minuit » 17,7 → 11,1 s (titre inchangé : à expliquer) | son 0,23 s avant le repère, 11,1 s | « Atlas », 5,5 s |
| frontière, 180 s (c) | 17,8 → 17,1 s (titre inchangé : à expliquer) | son 0,31 s avant le repère, 16,8 s | « Atlas », 11,2 s |
| même chose en WebKit (w, 30 s, trois cas) | identique à 0,2 s près | identique | identique |

Le bandeau « Le Mac ne répond pas » se pose entre 12,1 et 15,0 s, et « Le Mac répond de nouveau. »
s'affiche au réveil. Aucun rechargement (`performance.timeOrigin` identique) dans les six cas.
`pending_on_device` vaut 0 partout : **rien ne garde les écoutes faites pendant la coupure**.

## Ce qui reste, dans cet ordre

1. Expliquer les deux lignes « frontière » où la position baisse alors que le titre ne change pas
   (17,8 → 17,1 et 17,7 → 11,1). Mesure avant de conclure : c'est peut-être le titre qui boucle, un
   `load()` qui repart de zéro, ou la sonde qui lit le mauvais titre. Ne corrige rien avant de savoir.
2. Transformer ces mesures en assertions dans `scripts/qa_flow_sleep.js` : au réveil, le son repart
   sans geste, sur le même titre à la position quittée, ou sur le titre suivant quand le précédent
   s'est terminé pendant le sommeil ; cas Mac 1440 × 900 à ajouter, ainsi que la coupure en cours de
   chargement d'un titre non gardé (le relais bride déjà l'audio pour ça).
3. Corriger ce que 1 et 2 révèlent (le trou connu : à la frontière, `next(auto)` met
   `playing: false` quand le suivant n'est pas jouable et rien ne relance au retour ; si Safari refuse
   un `play()` sans geste, une ligne d'état avec « Reprendre », forme D7).
4. **Étape 3 du brief, non commencée** : les écoutes faites pendant que le Mac ne répond pas ne se
   perdent plus (heure réelle de l'écoute, envoi au retour, une seule fois chacune, `played_at` accepté
   et borné côté serveur, unicité, contrat et tests).
5. Les preuves : une mutation par règle, suite complète, géométrie de référence, 48 captures, `docs/`
   (ROADMAP A4, ETAT, contrat, DESIGN si besoin).

## Points d'attention

- Le relais `qa_sleep.py` écrit une trace `BrokenPipeError` quand le navigateur coupe une requête
  pendante au réveil : c'est normal, ne le traite pas comme un défaut.
- `console.log` du relais à surveiller : il ne doit jamais rester lancé (aucun serveur, aucun processus
  suspendu par `STOP` à la fin ; `ps -o pid,stat` doit ne rien montrer en `T`).
- Ne touche ni au vrai Melos (8642) ni à `~/Library/Application Support/Melos`.
