#!/bin/bash
# Montre une icône de Melos en apparence claire et sombre, rendue par le moteur d’icônes de macOS.
#
#   bash scripts/icon_appearance.sh <icone-1024.png> <dossier de sortie>
#
# L’icône doit être au format du Mac (corps arrondi sur fond transparent, comme
# static/icons/icon-macos-1024.png). Le script fabrique un faux .app jetable autour d’elle dans le
# dossier de sortie, puis écrit <nom>-clair.png et <nom>-sombre.png. Sur l’icône actuelle, le rendu
# sombre est noir sur noir : c’est le défaut que l’iPhone montre en mode sombre.
# Rien n’est installé ni lancé ; le faux .app reste dans le dossier de sortie.
set -euo pipefail
SRC=${1:?icône PNG 1024 attendue}
OUT=${2:?dossier de sortie attendu}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
NAME=$(basename "$SRC" .png)
BIN="$OUT/icon_appearance"
[ -x "$BIN" ] || clang -fobjc-arc -framework Foundation -framework CoreGraphics -framework ImageIO \
  "$HERE/icon_appearance.m" -o "$BIN"

APP="$OUT/$NAME.app"; SET="$OUT/$NAME.iconset"
rm -rf "$APP" "$SET"; mkdir -p "$APP/Contents/Resources" "$APP/Contents/MacOS" "$SET"
for s in 16 32 128 256 512; do
  sips -z $s $s "$SRC" --out "$SET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) "$SRC" --out "$SET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns -o "$APP/Contents/Resources/AppIcon.icns" "$SET"
# Un identifiant neuf à chaque fois : le cache d’icônes du système ne resservira pas un ancien rendu.
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>fr.aurelientrouble.melos.icone-essai.$(date +%s).$RANDOM</string>
<key>CFBundleName</key><string>$NAME</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleExecutable</key><string>essai</string>
</dict></plist>
PLIST
printf '#!/bin/sh\n' > "$APP/Contents/MacOS/essai"; chmod +x "$APP/Contents/MacOS/essai"

"$BIN" "$APP" "$OUT/$NAME-clair.png" 0
"$BIN" "$APP" "$OUT/$NAME-sombre.png" 1
echo "$OUT/$NAME-clair.png"
echo "$OUT/$NAME-sombre.png"
