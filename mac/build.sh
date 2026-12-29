#!/bin/bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="$HOME/Applications"
BIN="$HOME/.local/bin"
TARGET="$(uname -m)-apple-macos26.0"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

fail() { echo "$1" >&2; exit 1; }

command -v swiftc >/dev/null || fail "Swift compiler not found. Install Apple's Command Line Tools first: xcode-select --install"
[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 26 ] || fail "The Mac app and Apple Vision helper require macOS 26 or newer. Use the command line with Tesseract on older versions."
DOC2MD="$(command -v doc2md)" || fail "doc2md command not found. Install it first: pip3 install -e ."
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

build_ocr() {
  mkdir -p "$BIN"
  swiftc -O -parse-as-library -swift-version 5 -target "$TARGET" -o "$WORK/doc2md-ocr" "$HERE/ocr.swift"
  mv "$WORK/doc2md-ocr" "$BIN/doc2md-ocr"
  echo "Installed Apple Vision OCR helper: $BIN/doc2md-ocr"
}

build_app() {
  local app="$WORK/doc2md.app"
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  swiftc -O -parse-as-library -swift-version 6 -target "$TARGET" -o "$app/Contents/MacOS/doc2md" "$HERE"/app/*.swift
  cp "$HERE/../doc2md/defaults.json" "$WORK/icon.icns" "$app/Contents/Resources/"

  plutil -create xml1 "$app/Contents/Info.plist"
  set_plist "$app" CFBundleName -string doc2md
  set_plist "$app" CFBundleExecutable -string doc2md
  set_plist "$app" CFBundleIdentifier -string com.nixonsucuc.doc2md
  set_plist "$app" CFBundlePackageType -string APPL
  set_plist "$app" CFBundleIconFile -string icon
  set_plist "$app" LSMinimumSystemVersion -string 26.0
  set_plist "$app" NSHighResolutionCapable -bool true
  set_plist "$app" Doc2mdExecutable -string "$DOC2MD"
  set_plist "$app" CFBundleDocumentTypes -json \
    '[{"CFBundleTypeName":"Document","CFBundleTypeRole":"Viewer","LSHandlerRank":"None","LSItemContentTypes":["public.item"]}]'

  codesign --force --sign - "$app" 2>/dev/null
  mkdir -p "$APPS"
  rm -rf "$APPS/doc2md.app"
  mv "$app" "$APPS/"
  echo "Installed Mac app: $APPS/doc2md.app"
}

make_icon
build_ocr
build_app
