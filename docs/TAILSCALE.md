# Tailscale, pas à pas

Tailscale relie ton Mac et ton iPhone dans un réseau privé, chiffré, qui marche depuis n’importe où : à la maison, en 4G, dans un hôtel. Aucun port n’est ouvert sur Internet et rien n’est publié. C’est gratuit pour un usage personnel.

Sans Tailscale, Melos marche déjà chez toi, sur le même Wi-Fi. Avec, il marche partout.

## 1. Sur le Mac

1. Va sur https://tailscale.com/download/mac et télécharge la version **Standalone** (pas celle du Mac App Store : la version autonome sait faire plus, notamment `tailscale serve`).
2. Ouvre le fichier `.pkg` et suis l’installation. macOS demande ton mot de passe.
3. Lance **Tailscale** depuis Applications. Une icône apparaît dans la barre des menus, en haut à droite.
4. Clique dessus, puis **Log in**. Une page s’ouvre dans le navigateur : choisis le compte que tu veux (Google, Apple, GitHub, Microsoft). Retiens-le, l’iPhone devra utiliser le même.
5. Au premier lancement, macOS peut demander d’autoriser une **extension système** : Réglages Système › Confidentialité et sécurité › autoriser Tailscale, puis relancer l’app. L’icône devient noire quand c’est connecté.
6. Vérifie l’adresse du Mac : clique sur l’icône Tailscale, l’entrée du haut affiche quelque chose comme `100.x.y.z` et le nom de la machine.

## 2. Sur l’iPhone

1. Installe **Tailscale** depuis l’App Store (éditeur Tailscale Inc.).
2. Ouvre l’app, **Log in**, et choisis **exactement le même compte** que sur le Mac.
3. Autorise l’ajout de la configuration VPN quand iOS le demande (Face ID ou code).
4. Bascule l’interrupteur en haut de l’écran sur **Connected**.

## 3. Vérifier que les deux se voient

Sur le Mac, l’icône Tailscale liste les machines connectées : l’iPhone doit y apparaître. Dans https://login.tailscale.com/admin/machines, les deux machines doivent être vertes.

Dans Melos, Réglages › « Sur l’iPhone » : une ligne **Tailscale** apparaît maintenant avec l’adresse `http://100.x.y.z:8642`. Si elle n’y est pas, c’est que Tailscale n’est pas connecté sur le Mac ; Melos ne la voit qu’une fois l’interface réseaux portée par Tailscale.

## 4. Utiliser Melos depuis l’iPhone

1. Sur l’iPhone, ouvre Safari et tape l’adresse `http://100.x.y.z:8642` (celle affichée dans les réglages de Melos).
2. Partager › **Sur l’écran d’accueil**. Melos s’installe comme une app, plein écran.
3. Ça marche en 4G, en Wi-Fi, chez quelqu’un d’autre : le Mac doit seulement être allumé.

L’adresse `100.x.y.z` ne change pas, tu peux l’enregistrer une fois pour toutes. Tu peux aussi lui donner un nom lisible : dans l’administration Tailscale, active **MagicDNS** (onglet DNS) ; le Mac devient joignable à `http://nom-du-mac.<ton-réseau>.ts.net:8642`, plus simple à retenir.

## 5. Facultatif : HTTPS et Melos hors ligne

Un service worker, ce qui permet à une PWA de s’ouvrir sans le Mac, exige HTTPS. Tailscale sait fournir ce certificat :

```bash
tailscale serve --bg 8642
```

Melos devient accessible à `https://nom-du-mac.<ton-réseau>.ts.net` (MagicDNS et HTTPS activés dans l’administration Tailscale). Sur l’iPhone, cette adresse s’ajoute à l’écran d’accueil comme les autres, et la coque de l’app s’ouvre même quand le Mac dort.

Pour l’arrêter : `tailscale serve reset`.

## 6. Le Mac doit rester éveillé

- Sur secteur, Réglages Système › Batterie › **Empêcher la mise en veille automatique lorsque l’écran est éteint**.
- Capot fermé, un MacBook dort quoi qu’il arrive : Melos s’arrête de répondre.

## 7. Si ça ne marche pas

| Symptôme | Cause probable |
|---|---|
| Pas de ligne Tailscale dans les réglages de Melos | Tailscale n’est pas connecté sur le Mac, ou l’extension système n’est pas autorisée |
| L’iPhone charge puis « Le Mac ne répond pas » | iPhone hors Tailscale (interrupteur à off), ou Mac en veille |
| `100.x.y.z:8642` ne répond pas du tout | Le compte n’est pas le même sur les deux appareils ; vérifie dans l’administration Tailscale |
| macOS demande d’autoriser les connexions entrantes pour Melos | Accepte : sinon l’iPhone ne joint pas le serveur |
| La musique s’arrête quand l’iPhone se verrouille | Melos doit avoir été ouvert depuis son icône d’écran d’accueil, pas depuis un onglet Safari |

## Ce que Tailscale ne fait pas

Il ne rend pas Melos accessible à quelqu’un d’autre que tes appareils, il ne publie rien, et il ne remplace pas une sauvegarde. Le port 8642 reste fermé sur Internet.
