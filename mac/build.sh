#!/bin/bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="$HOME/Applications"
BIN="$HOME/.local/bin"
TARGET="$(uname -m)-apple-macos26.0"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

fail() { echo "$1" >&2; exit 1; }

command -v swiftc >/dev/null || fail "Install the Command Line Tools first: xcode-select --install"
[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 26 ] || fail "The Mac apps need macOS 26. doc2md itself works without them, using Tesseract."
DOC2MD="$(command -v doc2md)" || fail "Install doc2md first: pip3 install -e ."
DOC2MD="$(cd "$(dirname "$DOC2MD")" && pwd)/doc2md"

make_icon() {
  local iconset="$WORK/icon.iconset"
  mkdir -p "$iconset"
  for size in 16 32 128 256 512; do
    sips -z $size $size "$HERE/icon.png" --out "$iconset/icon_${size}x${size}.png" >/dev/null
    sips -z $((size * 2)) $((size * 2)) "$HERE/icon.png" --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
  done
  iconutil -c icns "$iconset" -o "$WORK/icon.icns"
}

set_plist() { plutil -replace "$2" "$3" "$4" "$1/Contents/Info.plist"; }

install_app() {
  codesign --force --deep --sign - "$1" 2>/dev/null
  mkdir -p "$APPS"
  rm -rf "$APPS/$(basename "$1")"
  mv "$1" "$APPS/"
  echo "installed $APPS/$(basename "$1")"
}

build_ocr() {
  mkdir -p "$BIN"
  swiftc -O -parse-as-library -swift-version 5 -target "$TARGET" -o "$WORK/doc2md-ocr" "$HERE/ocr.swift"
  mv "$WORK/doc2md-ocr" "$BIN/doc2md-ocr"
  echo "installed $BIN/doc2md-ocr"
}

build_droplet() {
  local app="$WORK/doc2md.app"
  osacompile -l JavaScript -o "$app" "$HERE/droplet.js"
  sed "s|__DOC2MD__|$DOC2MD|" "$HERE/convert.sh" >"$app/Contents/Resources/convert.sh"
  chmod +x "$app/Contents/Resources/convert.sh"
  replace_stock_icon "$app"
  set_plist "$app" CFBundleDocumentTypes -json \
    '[{"CFBundleTypeName":"Document","CFBundleTypeRole":"Viewer","LSItemContentTypes":["public.item"],"CFBundleTypeOSTypes":["****"]}]'
  set_plist "$app" CFBundleName -string doc2md
  set_plist "$app" CFBundleIdentifier -string com.nixonsucuc.doc2md.droplet
  install_app "$app"
}

replace_stock_icon() {
  rm -f "$1/Contents/Resources/Assets.car"
  cp "$WORK/icon.icns" "$1/Contents/Resources/$(plutil -extract CFBundleIconFile raw "$1/Contents/Info.plist").icns"
}

build_settings() {
  local app="$WORK/doc2md Settings.app"
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  swiftc -O -parse-as-library -swift-version 5 -target "$TARGET" \
    -o "$app/Contents/MacOS/doc2md Settings" "$HERE/Settings.swift"
  cp "$HERE/../doc2md/defaults.json" "$app/Contents/Resources/defaults.json"
  cp "$WORK/icon.icns" "$app/Contents/Resources/AppIcon.icns"
  plutil -create xml1 "$app/Contents/Info.plist"
  set_plist "$app" CFBundleName -string "doc2md Settings"
  set_plist "$app" CFBundleExecutable -string "doc2md Settings"
  set_plist "$app" CFBundleIdentifier -string com.nixonsucuc.doc2md.settings
  set_plist "$app" CFBundlePackageType -string APPL
  set_plist "$app" CFBundleIconFile -string AppIcon
  set_plist "$app" LSMinimumSystemVersion -string 26.0
  set_plist "$app" NSHighResolutionCapable -bool true
  install_app "$app"
}

make_icon
build_ocr
build_settings
build_droplet
