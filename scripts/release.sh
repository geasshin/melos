#!/bin/bash
# Publie une nouvelle version de Melos.
#
#   ./scripts/release.sh 0.2.0            # version explicite
#   ./scripts/release.sh patch|minor|major  # incrément depuis la version courante
#
# Ce que fait le script : met à jour __version__, commit, tag annoté, push du commit et du tag.
# GitHub Actions construit l’app, la teste, signe le DMG et publie la release.
# Prérequis : arbre Git propre, à jour sur main, gh authentifié.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

die() { echo "Melos : $*" >&2; exit 1; }

CURRENT="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' melos/__init__.py)"
[ -n "$CURRENT" ] || die "version introuvable dans melos/__init__.py"

ARG="${1:-}"
[ -n "$ARG" ] || die "usage : ./scripts/release.sh <version|patch|minor|major>"

IFS=. read -r MAJOR MINOR PATCH <<<"$CURRENT"
case "$ARG" in
  patch) NEXT="$MAJOR.$MINOR.$((PATCH + 1))" ;;
  minor) NEXT="$MAJOR.$((MINOR + 1)).0" ;;
  major) NEXT="$((MAJOR + 1)).0.0" ;;
  *) NEXT="$ARG" ;;
esac
case "$NEXT" in
  [0-9]*.[0-9]*.[0-9]*) ;;
  *) die "version invalide : $NEXT (attendu X.Y.Z)" ;;
esac

BRANCH="$(git rev-parse --abbrev-ref HEAD)"
[ "$BRANCH" = "main" ] || die "on publie depuis main, pas depuis $BRANCH"
[ -z "$(git status --porcelain)" ] || die "l’arbre Git n’est pas propre ; commit ou stash d’abord"
git fetch --quiet origin main || true
if git rev-parse --verify -q origin/main >/dev/null; then
  [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "main local et origin/main divergent ; pull ou push d’abord"
fi

echo "Melos $CURRENT → $NEXT"
sed -i '' "s/^__version__ = \"$CURRENT\"/__version__ = \"$NEXT\"/" melos/__init__.py
grep -q "__version__ = \"$NEXT\"" melos/__init__.py || die "la version n’a pas été écrite"
sed -i '' "s/APP_VERSION = '${CURRENT}-cloud'/APP_VERSION = '${NEXT}-cloud'/" cloud/src/env.ts
grep -q "APP_VERSION = '${NEXT}-cloud'" cloud/src/env.ts || die "la version cloud n’a pas été écrite"

.venv/bin/python -m pytest -q || die "tests en échec ; rien n’est publié"
(cd cloud && npm run typecheck && npm test) || die "tests cloud en échec ; rien n’est publié"

git add melos/__init__.py cloud/src/env.ts
git commit -qm "Melos $NEXT"
git tag -a "v$NEXT" -m "Melos $NEXT"
git push origin main
git push origin "v$NEXT"

echo
echo "Tag v$NEXT poussé. GitHub Actions construit et publie :"
echo "  gh run watch --repo $(git config --get remote.origin.url | sed -E 's#.*github.com[:/]([^/]+/[^/.]+).*#\1#')"
echo "  gh release view v$NEXT --web"
