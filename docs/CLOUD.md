# Melos Cloud (100 % Cloudflare)

Cette branche (`feat/cloud`) fait tourner Melos H24 sans Mac allumé ni Tailscale, dans les paliers gratuits de Cloudflare :

- **Worker unique + Workers Static Assets** : sert la PWA existante (`static/`) et toute l’API `/api/*` sur la même origine HTTPS (`*.workers.dev` ou domaine perso).
- **D1 (SQLite)** : métadonnées, playlists, mix, écoutes, historique, recherche FTS5, clés Face ID / Touch ID.
- **R2 (privé)** : audio `.m4a` et pochettes (jamais exposé publiquement, streamé avec `Range` 206/416 via le Worker).
- **Authentification mono-utilisateur embarquée** : mot de passe (PBKDF2-SHA256) + **Passkeys Face ID / Touch ID** (WebAuthn), cookie `HttpOnly; SameSite=Lax; Secure` de 90 jours.
- **Garde-fou 0 €** : `CLOUD_R2_QUOTA_BYTES` bloque automatiquement tout nouvel upload au-delà de **9,5 Go** (sous la limite gratuite de 10 Go R2).

---

## 1. Créer les ressources Cloudflare (une seule fois)

```bash
cd cloud
npm install
npx wrangler login

# 1. Base D1
npx wrangler d1 create melos-db
# -> copier cloud/wrangler.jsonc vers cloud/wrangler.local.jsonc (ignoré par Git) et y coller le database_id

# 2. Bucket R2 privé (ne pas activer l'accès public r2.dev)
npx wrangler r2 bucket create melos-media

# 3. Appliquer le schéma SQLite + FTS5
npm run migrate:remote
```

## 2. Configurer les secrets (jamais dans Git)

```bash
node scripts/hash-password.mjs "ton-mot-de-passe-long"
# Puis enregistrer chaque valeur :
npx wrangler secret put AUTH_PASSWORD_HASH
npx wrangler secret put SESSION_SECRET
npx wrangler secret put SYNC_TOKEN
```

## 3. Déployer le Worker

```bash
npm run deploy
```

Note l’URL HTTPS renvoyée (ex. `https://melos-cloud.<sous-domaine>.workers.dev`).

## 4. Migrer ta bibliothèque locale (Mac -> R2 + D1)

La base locale est lue **strictement en lecture seule**, et tes fichiers dans `~/Music/Melos` ne bougent jamais.

```bash
# Configurer ~/.config/melos/cloud.json (hors dépôt Git)
# {"url": "https://melos-cloud.<sous-domaine>.workers.dev", "token": "<SYNC_TOKEN>"}

# Simulation (vérifie le poids et la limite de 9,5 Go sans rien envoyer)
.venv/bin/python -m melos.cloud_sync migrate --dry-run

# Migration réelle (idempotente et reprenable si interrompue)
.venv/bin/python -m melos.cloud_sync migrate
```

## 5. Activer Face ID / Touch ID

1. Ouvre l’URL HTTPS sur ton iPhone (Safari › Partager › **Sur l’écran d’accueil**).
2. Connecte-toi une première fois avec ton mot de passe.
3. Va dans **Réglages › Sécurité › Ajouter** pour enregistrer Face ID (iPhone) ou Touch ID (Mac).

## 6. Ajouter de nouveaux morceaux depuis le Mac

- **Via l’app macOS (`Melos.app`)** :
  `Melos.app` lit directement `~/.config/melos/cloud.json` (et propose un écran natif de connexion **Melos › Configurer Melos Cloud…** si le fichier manque — plus besoin de `defaults write`). L’app lance automatiquement l’agent léger en processus enfant (`--interval 15`, premier contrôle immédiat au lancement, relances progressives en cas de panne, coupé immédiatement à `⌘Q`), accepte le glisser-déposer et la sélection de fichiers/dossiers audio vers R2, et expose **Melos › Sauvegarder la base (D1)** et **Relancer l’agent**.
- **Push direct de fichiers locaux** :
  ```bash
  .venv/bin/python -m melos.cloud_sync push "/chemin/vers/album"
  ```
- **Agent seul en terminal** :
  ```bash
  .venv/bin/python -m melos.cloud_sync agent --interval 15
  ```
- **Sauvegarde locale des métadonnées D1** :
  ```bash
  .venv/bin/python -m melos.cloud_sync backup
  ```
  Enregistre un instantané JSON (playlists, favoris, historique d’écoutes, sans aucun secret d’auth) dans `~/Library/Application Support/Melos/cloud-backups/` (`chmod 600`, 10 derniers conservés).

## 7. Tâche planifiée quotidienne (Cron Trigger)

Le Worker exécute chaque nuit à `04:00 UTC` (`triggers.crons` : `0 4 * * *`) : purge des défis WebAuthn expirés, rafraîchissement des **Mix du jour**, rétention de 30 jours du **Radar** et vérification des nouvelles sorties Deezer des artistes suivis.

## Développement local (sans compte Cloudflare)

```bash
cd cloud
node scripts/hash-password.mjs "melos-local-test" > .dev.vars
npm run migrate:local
npm test
npm run dev
```
