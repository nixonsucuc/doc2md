#!/bin/bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="$HOME/Applications"
BIN="$HOME/.local/bin"
TARGET="$(uname -m)-apple-macos26.0"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

fail() { echo "$1" >&2; exit 1; }

case "${1:-}" in
  "")
    DOC2MD="$(command -v doc2md)" || fail "doc2md command not found. Install it first: pip3 install -e ."
    DOC2MD="$(cd "$(dirname "$DOC2MD")" && pwd)/doc2md"
    ;;
  --standalone) [ "$(uname -m)" = arm64 ] || fail "The standalone app is built on Apple silicon." ;;
  *) fail "Usage: mac/build.sh [--standalone]" ;;
esac
command -v swiftc >/dev/null || fail "Swift compiler not found. Install Apple's Command Line Tools first: xcode-select --install"
[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 26 ] || fail "The Mac app and Apple Vision helper require macOS 26 or newer. Use the command line with Tesseract on older versions."
PYTHON_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18+20261215-aarch64-apple-darwin-install_only_stripped.tar.gz"
PYTHON_SHA256="d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$HERE/../pyproject.toml")"
APP="$WORK/doc2md.app"
PYMUPDF_VERSION=2.3
PYMUPDF_MODELS=(layout_rf2.4.1+imf1.onnx layout_rf2.4.1+imf1.yaml feature_imf1.onnx table_grid_model_v4_ep.onnx)
UNUSED_PACKAGES=(pip magika networkx protobuf flatbuffers)
UNUSED_FILES=(
  onnxruntime/{backend,datasets,quantization,tools,transformers} onnxruntime/capi/libonnxruntime.*.dylib
  numpy/{f2py,typing,random,ma,polynomial,fft,testing}
  pymupdf/{mupdf-devel,_tgif.so} pymupdf4llm-*.dist-info pymupdf_layout-*.dist-info
  lxml/includes
)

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
  swiftc -O -parse-as-library -swift-version 5 -target "$TARGET" -o "$WORK/doc2md-ocr" "$HERE/ocr.swift"
}

build_app() {
  local app="$APP"
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  swiftc -O -parse-as-library -swift-version 6 -target "$TARGET" -o "$app/Contents/MacOS/doc2md" "$HERE"/app/*.swift
  cp "$HERE/../doc2md/defaults.json" "$WORK/icon.icns" "$app/Contents/Resources/"

  plutil -create xml1 "$app/Contents/Info.plist"
  set_plist "$app" CFBundleName -string doc2md
  set_plist "$app" CFBundleExecutable -string doc2md
  set_plist "$app" CFBundleIdentifier -string com.nixonsucuc.doc2md
  set_plist "$app" CFBundlePackageType -string APPL
  set_plist "$app" CFBundleIconFile -string icon
  set_plist "$app" CFBundleShortVersionString -string "$VERSION"
  set_plist "$app" CFBundleVersion -string "$VERSION"
  set_plist "$app" LSMinimumSystemVersion -string 26.0
  set_plist "$app" NSHighResolutionCapable -bool true
  set_plist "$app" NSAppTransportSecurity -json '{"NSAllowsLocalNetworking":true}'
  set_plist "$app" CFBundleDocumentTypes -json \
    '[{"CFBundleTypeName":"Document","CFBundleTypeRole":"Viewer","LSHandlerRank":"None","LSItemContentTypes":["public.item","public.folder"]}]'
  set_plist "$app" NSServices -json '[
    {"NSMenuItem":{"default":"Convert to Markdown"},"NSMessage":"convertFiles","NSPortName":"doc2md","NSSendFileTypes":["public.item","public.folder"],"NSRequiredContext":{}},
    {"NSMenuItem":{"default":"Copy as Markdown"},"NSMessage":"copyAsMarkdown","NSPortName":"doc2md","NSSendTypes":["public.html","public.rtf","public.utf8-plain-text"],"NSRequiredContext":{}}
  ]'
}

write_launcher() {
  printf '#!/bin/sh\n%s\n' "$1" > "$APP/Contents/Resources/doc2md"
  chmod +x "$APP/Contents/Resources/doc2md"
}

sign() {
  local log
  log="$(codesign --force --sign - "$@" 2>&1)" || fail "$log"
}

convert_sample() {
  local attempt
  mkdir -p "$1"
  for attempt in 1 2 3 4 5; do
    env -i HOME="$1" TMPDIR="$1" PATH=/usr/bin:/bin sandbox-exec -p '(version 1)(allow default)(deny network*)' \
      "$APP/Contents/Resources/doc2md" --no-vision "$HERE/../tests/sample.pdf" >/dev/null
    grep -q 'Could not read text' "$1/Downloads/doc2md/sample/sample.md" || return 0
    rm -rf "$1/.config"
    echo "Apple Vision is not ready for a new helper yet (attempt $attempt of 5)."
  done
  fail "Apple Vision could not read the picture in the sample PDF."
}

check_standalone() {
  local home="$WORK/empty-home"
  local markdown="$home/Downloads/doc2md/sample/sample.md"
  convert_sample "$home"
  grep -q 'Quarterly report' "$markdown" || fail "The packaged app did not read a sample PDF."
  grep -q 'INVOICE 4250' "$markdown" || fail "The packaged app did not read the text inside a picture."
  grep -qF '| North | 1,204 | 1,377 |' "$markdown" || fail "The packaged app did not keep a PDF table as a table."
  diff -r -x report.json "$WORK/full-home/Downloads" "$home/Downloads" || fail "Removing unused files changed the Markdown. Update the lists at the top of mac/build.sh."
  [ "$(ls -A "$home")" = Downloads ] || fail "Converting left extra files behind: $(ls -A "$home")"
  codesign --verify --deep --strict "$APP" || fail "The packaged app's signature broke after running."
}

remove() {
  local pattern path
  for pattern in "$@"; do
    for path in $pattern; do
      [ -e "$path" ] || fail "Nothing to remove at $path. A dependency changed: check what the app opens, then update the lists at the top of mac/build.sh."
      rm -rf "$path"
    done
  done
}

remove_unused() {
  local package file models=pymupdf/layout/resources/onnx
  cd "$1"
  [ -d "pymupdf-$PYMUPDF_VERSION.dist-info" ] || fail "The lists at the top of mac/build.sh were checked with PyMuPDF $PYMUPDF_VERSION. Check them again with $(ls -d pymupdf-*.dist-info)."
  for file in "${PYMUPDF_MODELS[@]}"; do
    [ -f "$models/$file" ] || fail "PyMuPDF no longer ships $file. Check which models it opens."
  done
  for file in "$models"/*; do
    [[ " ${PYMUPDF_MODELS[*]} " == *" ${file##*/} "* ]] || rm "$file"
  done
  remove "${UNUSED_FILES[@]}"
  for package in "${UNUSED_PACKAGES[@]}"; do
    remove "$package-*.dist-info"
    if [ "$package" = protobuf ]; then remove google; else remove "$package"; fi
  done
  find . -type d -name tests -prune -exec rm -rf {} +
  find . \( -name '*.so' -o -name '*.dylib' \) -type f -print0 | while IFS= read -r -d '' file; do
    strip -x -o "$WORK/stripped" "$file" 2>"$WORK/strip.log" || fail "$(cat "$WORK/strip.log")"
    codesign --verify "$WORK/stripped" 2>/dev/null || sign "$WORK/stripped"
    mv -f "$WORK/stripped" "$file"
  done
  cd - >/dev/null
}

collect_licenses() {
  local library="$1" licenses="$APP/Contents/Resources/licenses" info name mupdf
  mupdf="$(sed -n "s/^mupdf_version = '\(.*\)'/\1/p" "$library/site-packages/pymupdf/mupdf_info.py")"
  [ -n "$mupdf" ] || fail "Could not read the MuPDF version."
  mkdir -p "$licenses"
  cp "$HERE/../LICENSE" "$licenses/doc2md.txt"
  cp "$library/LICENSE.txt" "$licenses/python.txt"
  for info in "$library"/site-packages/*.dist-info; do
    name="$(basename "$info" .dist-info)"
    mkdir "$licenses/$name"
    cp -R "$HERE/licenses/${name%-*}"* "$library/site-packages/${name%-*}"/{LICENSE,ThirdPartyNotices.txt} "$info"/{licenses,LICEN[CS]E*,COPYING} "$licenses/$name/" 2>/dev/null || true
    [ -n "$(ls -A "$licenses/$name")" ] || fail "No licence text for $name. Add it to mac/licenses."
  done
  cat > "$licenses/SOURCE.txt" <<END
doc2md's own code is under the MIT License. This app also contains PyMuPDF and MuPDF, which are under the GNU Affero General Public License 3.0, so the app as a whole is distributed under that license.

Source of this build:
doc2md $VERSION, including mac/build.sh, which built this app: https://github.com/nixonsucuc/doc2md/tree/$(git -C "$HERE" rev-parse HEAD)$(git -C "$HERE" diff --quiet HEAD || echo " plus uncommitted changes")
PyMuPDF $PYMUPDF_VERSION: https://github.com/pymupdf/PyMuPDF/tree/$PYMUPDF_VERSION
MuPDF $mupdf: https://github.com/ArtifexSoftware/mupdf/tree/$mupdf
PyMuPDF's layout code and models: https://github.com/ArtifexSoftware/pymupdf_layout/tree/$PYMUPDF_VERSION
PyMuPDF's Markdown code: https://github.com/pymupdf/pymupdf4llm/tree/$PYMUPDF_VERSION
END
}

install_here() {
  mkdir -p "$BIN" "$APPS"
  mv "$WORK/doc2md-ocr" "$BIN/doc2md-ocr"
  echo "Installed Apple Vision OCR helper: $BIN/doc2md-ocr"
  write_launcher "exec $(printf %q "$DOC2MD") \"\$@\""
  sign "$APP"
  rm -rf "$APPS/doc2md.app"
  mv "$APP" "$APPS/"
  echo "Installed Mac app: $APPS/doc2md.app"
}

package_standalone() {
  local resources="$APP/Contents/Resources" out="$HERE/../dist"
  curl -fsSL "$PYTHON_URL" -o "$WORK/python.tar.gz"
  echo "$PYTHON_SHA256  $WORK/python.tar.gz" | shasum -a 256 -c - >/dev/null || fail "The Python download did not match its checksum."
  tar xzf "$WORK/python.tar.gz" -C "$resources"
  "$resources/python/bin/python3" -m pip install -q --disable-pip-version-check --no-compile "$HERE/.."
  local library="$resources/python/lib/python3.13"
  rm -rf "$library"/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3} "$resources"/python/{include,share} "$resources"/python/lib/{tcl*,tk*,itcl*,thread*,libtcl*,libtk*} "$library"/lib-dynload/_tkinter*
  find "$resources/python/bin" ! -name python3 ! -name python3.13 ! -type d -delete
  rm -rf "$resources"/python/lib/{libpython*,pkgconfig} "$library"/site-packages/doc2md-*/direct_url.json
  "$resources/python/bin/python3" -m compileall -q --invalidation-mode unchecked-hash "$library" >/dev/null || true
  mv "$WORK/doc2md-ocr" "$APP/Contents/MacOS/doc2md-ocr"
  write_launcher 'here="$(cd "$(dirname "$0")" && pwd)"
export DOC2MD_OCR="$here/../MacOS/doc2md-ocr"
exec "$here/python/bin/python3" -I -B -m doc2md "$@"'
  convert_sample "$WORK/full-home"
  remove_unused "$library/site-packages"
  collect_licenses "$library"
  sign --deep "$APP"
  check_standalone
  mkdir -p "$out"
  mkdir "$WORK/disk"
  mv "$APP" "$WORK/disk/"
  ln -s /Applications "$WORK/disk/Applications"
  hdiutil create -quiet -srcfolder "$WORK/disk" -volname doc2md -format UDRO "$WORK/padded.dmg"
  hdiutil convert -quiet "$WORK/padded.dmg" -format ULMO -ov -o "$out/doc2md-$VERSION.dmg"
  echo "Packaged $(du -h "$out/doc2md-$VERSION.dmg" | cut -f1 | tr -d ' ') download: dist/doc2md-$VERSION.dmg"
}

make_icon
build_ocr
build_app
if [ "${1:-}" = --standalone ]; then package_standalone; else install_here; fi
