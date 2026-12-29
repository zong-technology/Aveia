#!/bin/bash
# Build unsigned Aveia IPA on macOS + Xcode (GitHub macos-latest or local Mac).
# No Apple team/certificate needed to build; user signs the IPA themselves.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUTPUT="${1:-$ROOT/dist/Aveia-unsigned.ipa}"
if ! command -v xcrun >/dev/null 2>&1; then
  echo "A macOS machine with Xcode and the iPhoneOS SDK is required." >&2
  exit 1
fi
SDK="$(xcrun --sdk iphoneos --show-sdk-path)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/aveia-ipa.XXXXXX")"
APP="$WORK/Payload/Aveia.app"
mkdir -p "$APP/web" "$(dirname "$OUTPUT")"
# Compile the Swift shell for real devices (arm64, iOS 17+), no signing.
xcrun --sdk iphoneos swiftc -O -parse-as-library \
  -target arm64-apple-ios16.0 \
  -sdk "$SDK" \
  -framework SwiftUI -framework WebKit -framework UIKit \
  "$ROOT/AveiaApp/AveiaApp.swift" \
  -o "$APP/Aveia"
cp "$ROOT/AveiaApp/Info.plist" "$APP/Info.plist"
cp "$ROOT/AveiaApp/AppIcon-512.png" "$APP/AppIcon-512.png"
cp "$ROOT/AveiaApp/web/"* "$APP/web/"
printf 'APPL????' > "$APP/PkgInfo"
xcrun lipo "$APP/Aveia" -verify_arch arm64
file "$APP/Aveia"
(cd "$WORK" && ditto -c -k --keepParent Payload "$OUTPUT")
unzip -Z1 "$OUTPUT" | grep -Fx "Payload/Aveia.app/Aveia"
shasum -a 256 "$OUTPUT"
echo "Unsigned iPhoneOS IPA: $OUTPUT"
