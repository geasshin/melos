#!/bin/bash
# Construit Melos.app (Python 3.13 embarqué), le DMG, le zip et SHA256SUMS.
# Idempotent. À lancer depuis n’importe où : bash desktop/build.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

APP_NAME="Melos"
BUNDLE_ID="fr.aurelientrouble.melos"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' melos/__init__.py | head -n 1)"
if [ -z "$VERSION" ]; then
  echo "Melos : version introuvable dans melos/__init__.py." >&2
  exit 1
fi

BUILD="$ROOT/build/app"
DIST="$ROOT/dist"
APP="$DIST/$APP_NAME.app"
CONTENTS="$APP/Contents"
MACOS="$CONTENTS/MacOS"
RES="$CONTENTS/Resources"
SERVER="$RES/server"
SP="$RES/site-packages"
PY_DST="$RES/python"
DMG="$DIST/$APP_NAME-$VERSION.dmg"
ZIP="$DIST/$APP_NAME-$VERSION-macos.zip"

echo "Melos $VERSION — construction de $APP"
# Le runtime précédent a pu être rendu non inscriptible : rendre le droit d’écriture
# avant de supprimer, sinon rm -rf ne peut pas vider les dossiers.
[ -e "$APP" ] && chmod -R u+w "$APP" 2>/dev/null || true
[ -e "$BUILD" ] && chmod -R u+w "$BUILD" 2>/dev/null || true
rm -rf "$BUILD" "$APP" "$DMG" "$ZIP"
mkdir -p "$BUILD" "$DIST" "$MACOS" "$RES"

# ---------------------------------------------------------------- icône
echo "Icône…"
ICON_SRC="$ROOT/static/icons/icon-macos-1024.png"
if [ ! -f "$ICON_SRC" ]; then
  echo "Melos : icône introuvable : $ICON_SRC" >&2
  exit 1
fi
ICONSET="$BUILD/AppIcon.iconset"
mkdir -p "$ICONSET"
make_icon() { sips -z "$1" "$1" "$ICON_SRC" --out "$ICONSET/icon_$2.png" >/dev/null; }
make_icon 16 16x16
make_icon 32 16x16@2x
make_icon 32 32x32
make_icon 64 32x32@2x
make_icon 128 128x128
make_icon 256 128x128@2x
make_icon 256 256x256
make_icon 512 256x256@2x
make_icon 512 512x512
make_icon 1024 512x512@2x
iconutil -c icns "$ICONSET" -o "$RES/AppIcon.icns"

# ---------------------------------------------------------------- binaire Swift
echo "Compilation de la coque AppKit/WKWebView…"
swiftc -O -swift-version 5 -target arm64-apple-macosx13.0 \
  -framework Cocoa -framework WebKit -framework UserNotifications \
  "$ROOT/desktop/MelosApp.swift" -o "$MACOS/Melos"

# ---------------------------------------------------------------- Info.plist
sed "s/__MELOS_VERSION__/$VERSION/g" "$ROOT/desktop/Info.plist" > "$CONTENTS/Info.plist"
plutil -lint "$CONTENTS/Info.plist" >/dev/null
printf 'APPL????' > "$CONTENTS/PkgInfo"

# ---------------------------------------------------------------- Python embarqué
if ! command -v uv >/dev/null 2>&1; then
  echo "Melos : uv est requis pour trouver le Python 3.13 (https://docs.astral.sh/uv/)." >&2
  exit 1
fi
# uv python find, même avec --no-project, rend le .venv du projet quand on lance depuis
# le dépôt : son bin/python pointe en absolu hors du bundle, et codesign refuse l’app.
# On lit donc l’installation gérée de uv et on choisit nous-mêmes le 3.13, puis on vérifie
# que c’est une installation autonome et relocalisable.
PY_DIR="$(uv python dir 2>/dev/null || true)"
PY_ROOT=""
if [ -n "$PY_DIR" ] && [ -d "$PY_DIR" ]; then
  for cand in $(ls -d "$PY_DIR"/cpython-3.13.*-*-none 2>/dev/null | sort -V -r); do
    if [ -x "$cand/bin/python3.13" ] && [ -f "$cand/lib/python3.13/os.py" ] && [ ! -f "$cand/pyvenv.cfg" ]; then
      PY_ROOT="$(cd "$cand" && pwd -P)"
      break
    fi
  done
fi
if [ -z "$PY_ROOT" ]; then
  PY_BIN="$(uv python find 3.13 2>/dev/null || true)"
  if [ -n "$PY_BIN" ] && [ -x "$PY_BIN" ]; then
    PY_ROOT="$(cd "$(dirname "$PY_BIN")/.." && pwd -P)"
  fi
fi
if [ -z "$PY_ROOT" ] || [ -f "$PY_ROOT/pyvenv.cfg" ] || [ ! -f "$PY_ROOT/lib/python3.13/os.py" ]; then
  echo "Melos : installation autonome de Python 3.13 introuvable." >&2
  echo "        L’installer avec uv : uv python install 3.13" >&2
  exit 1
fi
echo "Python embarqué : $PY_ROOT"
echo "  → $PY_DST"
ditto "$PY_ROOT" "$PY_DST"

# Retire le superflu : tests, IDE, Tk, en-têtes, caches.
rm -rf "$PY_DST/lib/python3.13/test" \
       "$PY_DST/lib/python3.13/idlelib" \
       "$PY_DST/lib/python3.13/tkinter" \
       "$PY_DST/lib/python3.13/turtledemo" \
       "$PY_DST/lib/python3.13/config-3.13-darwin" \
       "$PY_DST/lib/tcl"* "$PY_DST/lib/tk"* "$PY_DST/lib/itcl"* "$PY_DST/lib/thread"* \
       "$PY_DST/lib/libtcl"* "$PY_DST/lib/libtk"* \
       "$PY_DST/include" "$PY_DST/share"
rm -f "$PY_DST"/bin/idle3* "$PY_DST"/bin/pydoc3* "$PY_DST"/bin/python3-config
find "$PY_DST" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$PY_DST" -name '*.pyc' -delete

EMB_PREFIX="$("$PY_DST/bin/python3" -c 'import sys; print(sys.prefix)')"
case "$EMB_PREFIX" in
  "$PY_DST"*) ;;
  *)
    echo "Melos : le Python embarqué n’est pas relocalisable (sys.prefix = $EMB_PREFIX)." >&2
    exit 1
    ;;
esac
echo "  Python relocalisé : $EMB_PREFIX"

# Aucun lien symbolique ne doit pointer hors du bundle : codesign refuse alors l’app
# (« invalid destination for symbolic link in bundle »).
BAD_LINKS=""
while IFS= read -r -d '' link; do
  target="$(readlink "$link")"
  case "$target" in
    /*)
      case "$target" in
        "$PY_DST"/*) ;;
        *) BAD_LINKS="$BAD_LINKS
  $link -> $target" ;;
      esac
      ;;
  esac
done < <(find "$PY_DST" -type l -print0)
if [ -n "$BAD_LINKS" ]; then
  echo "Melos : des liens symboliques sortent du bundle :$BAD_LINKS" >&2
  exit 1
fi

mkdir -p "$SP"
echo "Dépendances Python…"
if ! uv pip install --python "$PY_DST/bin/python3" --target "$SP" -r "$ROOT/requirements.txt"; then
  echo "uv a échoué, repli sur pip du Python source…"
  "$PY_ROOT/bin/python3" -m pip install --quiet --upgrade --target "$SP" -r "$ROOT/requirements.txt"
fi

# ---------------------------------------------------------------- code de l’agent Cloud
echo "Copie de l’agent Python…"
mkdir -p "$SERVER"
ditto "$ROOT/melos" "$SERVER/melos"
find "$SERVER" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$SERVER" -name '*.pyc' -delete

PYTHONPATH="$SERVER:$SP" "$PY_DST/bin/python3" -c \
  'import melos, melos.cloud_sync, melos.updater, yt_dlp, ytmusicapi, mutagen; print("  melos", melos.__version__, "· yt-dlp", yt_dlp.version.__version__)'

# Les vérifications ci-dessus ont importé des modules : retirer les __pycache__
# créés avant de sceller le bundle.
find "$PY_DST" "$SP" "$SERVER" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$PY_DST" "$SP" "$SERVER" -name '*.pyc' -delete

# ---------------------------------------------------------------- signature ad hoc
echo "Signature ad hoc des Mach-O imbriqués…"
sign_file() {
  local path="$1"
  if file -b "$path" | grep -q 'Mach-O'; then
    codesign --force --sign - --timestamp=none "$path" >/dev/null
  fi
}
while IFS= read -r -d '' path; do
  sign_file "$path"
done < <(find "$PY_DST" "$SP" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -111 \) -print0)

# Le runtime embarqué ne doit jamais écrire dans le sceau : un lancement manuel
# du Python du bundle ne doit pas y déposer de __pycache__. On rend les dossiers
# non inscriptibles après la copie du DMG (ditto ne sait pas copier un arbre
# déjà en lecture seule vers une destination neuve).
echo "Signature de l’application…"
codesign --force --sign - --timestamp=none "$APP"

echo "DMG…"
STAGE="$BUILD/dmg"
rm -rf "$STAGE"
mkdir -p "$STAGE"
ditto "$APP" "$STAGE/$APP_NAME.app"
ln -s /Applications "$STAGE/Applications"

for bundle in "$APP" "$STAGE/$APP_NAME.app"; do
  for root in "$bundle/Contents/Resources/python" \
              "$bundle/Contents/Resources/site-packages" \
              "$bundle/Contents/Resources/server"; do
    find "$root" -type d -exec chmod a-w {} +
  done
done

codesign --verify --deep --strict --verbose=2 "$APP"
hdiutil create -quiet -volname "$APP_NAME" -srcfolder "$STAGE" -ov -format UDZO "$DMG"

echo "Zip…"
ditto -c -k --keepParent "$APP" "$ZIP"

(cd "$DIST" && shasum -a 256 "$(basename "$DMG")" "$(basename "$ZIP")" > SHA256SUMS)

APP_SIZE="$(du -sh "$APP" | awk '{print $1}')"
DMG_SIZE="$(du -sh "$DMG" | awk '{print $1}')"
ZIP_SIZE="$(du -sh "$ZIP" | awk '{print $1}')"

echo
echo "Terminé."
echo "  $APP  ($APP_SIZE)"
echo "  $DMG  ($DMG_SIZE)"
echo "  $ZIP  ($ZIP_SIZE)"
echo "  $DIST/SHA256SUMS"
