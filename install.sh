#!/bin/bash
set -euo pipefail

fail() { echo "$1" >&2; exit 1; }

main() {
  [ "$(uname -sm)" = "Darwin arm64" ] || fail "The doc2md app needs a Mac with Apple silicon."
  [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 26 ] || fail "The doc2md app needs macOS 26 or newer."

  local work volume url digest folder="${DOC2MD_APPLICATIONS:-/Applications}"
  [ -w "$folder" ] || { folder="$HOME/Applications"; mkdir -p "$folder"; }
  work="$(mktemp -d)"
  volume="$work/volume"
  trap 'hdiutil detach -quiet "'"$volume"'" 2>/dev/null || true; rm -rf "'"$work"'"' EXIT

  curl -fsSL -o "$work/release.json" https://api.github.com/repos/nixonsucuc/doc2md/releases/latest
  url="$(plutil -extract assets.0.browser_download_url raw "$work/release.json")"
  digest="$(plutil -extract assets.0.digest raw "$work/release.json")"

  echo "Downloading $(basename "$url")"
  curl -fL --progress-bar -o "$work/doc2md.dmg" "$url"
  [ "sha256:$(shasum -a 256 "$work/doc2md.dmg" | cut -d' ' -f1)" = "$digest" ] || fail "The download is damaged. Run this again."

  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$volume" "$work/doc2md.dmg" 2>/dev/null
  ditto "$volume/doc2md.app" "$work/doc2md.app"
  codesign --verify --deep --strict "$work/doc2md.app" || fail "The app is damaged. Run this again."
  rm -rf "$folder/doc2md.app"
  mv "$work/doc2md.app" "$folder/doc2md.app"
  echo "Installed $folder/doc2md.app"
}

main
