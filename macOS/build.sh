#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
target="${1:-$HOME/Applications/hyprwhspr.app}"
[[ "$target" = /* ]] || { echo 'Use an absolute path for the app destination.'; exit 1; }
[[ "$target" == */hyprwhspr.app ]] || { echo 'Specify a path ending in /hyprwhspr.app'; exit 1; }
if [[ -e "$target" ]] && [[ "$(defaults read "$target/Contents/Info" CFBundleIdentifier 2>/dev/null || true)" != local.hyprwhspr.mac ]]; then
  echo "Unexpected existing app at $target"; exit 1
fi
identity="${SIGN_IDENTITY:-$(security find-identity -v -p codesigning | awk '/Apple Development:/ && !found { print $2; found=1 }')}"
[[ -n "$identity" ]] || { echo 'No Apple Development identity found. For a local ad hoc build, run SIGN_IDENTITY=- ./build.sh'; exit 1; }
stage="$(mktemp -d "${TMPDIR:-/tmp}/hyprwhspr.XXXXXX")"
bundle="$stage/hyprwhspr.app/Contents"
mkdir -p "$bundle"/{MacOS,Resources}
swiftc -swift-version 5 -target arm64-apple-macos15.0 -O -parse-as-library Sources/*.swift -o "$bundle/MacOS/hyprwhspr"
cp Info.plist "$bundle/"
swift Tools/Icon.swift "$stage/Icon.iconset"
iconutil -c icns "$stage/Icon.iconset" -o "$bundle/Resources/Icon.icns"
cp Sounds/ping-{up,down,error}.wav LICENSE "$bundle/Resources/"
codesign --force --timestamp=none --options runtime --entitlements Entitlements.plist --sign "$identity" "$stage/hyprwhspr.app"
codesign --verify --strict "$stage/hyprwhspr.app"
"$bundle/MacOS/hyprwhspr" --test
mkdir -p "$(dirname "$target")"
if [[ -e "$target" ]]; then
  ditto "$stage/hyprwhspr.app" "$target"
  mv "$stage/hyprwhspr.app" "$stage/hyprwhspr.signed-stage"
else
  mv "$stage/hyprwhspr.app" "$target"
fi
codesign --verify --strict "$target"
echo "Installed $target"
