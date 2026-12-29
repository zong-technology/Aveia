# Native iOS build and verification

Installer **HOLD**. No signing, distribution or workflow dispatch is authorized by this checklist.

## Before build

- [ ] Check the cumulative patch with `git apply --check` on ci/aveia-ios-ipa at af10d17 before local replay.
- [ ] Confirm the macOS job invokes bash tools/build-unsigned-ipa.sh and collects dist/Aveia-unsigned.ipa only on success. Check that the tracked AppIcon-512.png exists. No provider credentials, provisioning profiles or signing steps are needed.
- [ ] On an authorized Mac record Xcode, Swift and SDK versions and lint the plist. Run from repository root in a clean workspace.

```bash
set -euo pipefail
xcodebuild -version
xcrun swiftc --version
xcrun --sdk iphoneos --show-sdk-version
plutil -lint AveiaApp/Info.plist
bash tools/build-unsigned-ipa.sh
```

## Artifact acceptance

- [ ] Save build log and SHA-256. After downloading the same revision's IPA compare its digest to the build log. Reject stale or mismatched output.
- [ ] Run the following with the downloaded IPA at the default path. Require successful archive checks, arm64 executable, platform IOS and minimum OS 16.0. Reject LC_CODE_SIGNATURE or any signing material.

```bash
set -euo pipefail
ipa=dist/Aveia-unsigned.ipa
shasum -a 256 "$ipa"
unzip -t "$ipa"
python3 tools/verify.py "$ipa"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
unzip -q "$ipa" -d "$tmp"
app="$tmp/Payload/Aveia.app"
plutil -p "$app/Info.plist"
xcrun lipo "$app/Aveia" -verify_arch arm64
xcrun vtool -show-build "$app/Aveia"
xcrun otool -l "$app/Aveia" > "$tmp/commands"
if grep -q LC_CODE_SIGNATURE "$tmp/commands"; then exit 1; fi
```

- [ ] Confirm com.aveia.app, executable Aveia and MinimumOSVersion 16.0. Only Aveia, Info.plist, PkgInfo and AppIcon-512.png belong under Payload/Aveia.app. No web assets, profiles, tokens or extensions.
- [ ] Keep device acceptance pending separate authorization. Check offline date/time, local file manifest refresh, team roster persistence, separate chat and gateway Keychain entries using dummy values, and inactive push/widgets without prompts. An unsigned archive cannot establish installation or runtime success.

## Pending prototype device tests

- [ ] Launch and open each screen without permission prompts. Rotate 3D without camera access. Check busy color, 2D switch, Reduce Motion and static mode.
- [ ] Request AR on supported hardware, deny then grant via Settings. Test unsupported hardware, interruption, dismissal and background camera release.
- [ ] Deny each speech permission separately. Test offline Mandarin with and without language support, microphone loss, manual stop, timeout, background and late callbacks.
- [ ] Cancel picker, switch images rapidly, test rotated Chinese and English text, blank and oversized files, offline iCloud failure and manual entry. Confirm no automatic chat submission.

## Dormant integrations

The unsigned build excludes AveiaWidget and leaves AVEIA_APNS undefined. Neither capability is provisioned. Keep installer HOLD.

- WidgetKit skeleton only. For future integration create an iOS 16+ Widget Extension target with its own bundle ID under the host ID, matching version and build numbers. Assign AveiaWidget/AveiaWidget.swift only to that target and select AveiaWidget/Info.plist as its processed plist. Link WidgetKit and SwiftUI. Embed the resulting .appex in host PlugIns and revise the archive verifier before changing the package. Check both gallery sizes and the static preview.
- Static preview needs no App Group. Future sharing requires the same registered App Group in both targets’ com.apple.security.application-groups entitlements and both profiles. Use the shared suite only for sanitized display data. Keep tokens and chat content out. Refresh timelines after updates.
- For a separately authorized device test enable Push Notifications on the host App ID and host target. The host aps-environment entitlement must match provisioning (development for sandbox, production for distribution). Only then define AVEIA_APNS on the host. No background delivery mode is needed for registration.
- Verify no startup prompt, explicit tap, denial, request error, registration failure and success. Check that no token is logged, persisted or sent. Registration alone provides no delivery service. Provider integration, token lifecycle and delivery testing remain pending.

## Request and target verification

- [ ] Run `python3 -B tools/mock_requests.py` with loopback available. Require four PASS MOCK lines. This independent Python model uses dummy credentials, HTTP on 127.0.0.1, a 150 ms response deadline for timeout and explicit task cancellation after receipt. It never changes host ATS. It does not execute Chat or validate URLSession.
- [ ] On a Mac lint the widget template and type-check the extension separately. Check the optional delegate branch without registering a device. Preserve diagnostics, including actor isolation and SDK deprecations.

```bash
set -euo pipefail
plutil -lint AveiaWidget/Info.plist
sdk=$(xcrun --sdk iphoneos --show-sdk-path)
flags=(-swift-version 5 -parse-as-library -typecheck -sdk "$sdk" -target arm64-apple-ios16.0)
xcrun --sdk iphoneos swiftc "${flags[@]}" -application-extension AveiaWidget/AveiaWidget.swift
xcrun --sdk iphoneos swiftc "${flags[@]}" -D AVEIA_APNS AveiaApp/*.swift
```

- [ ] Inspect the extracted binary with `xcrun otool -L "$app/Aveia"`. Check framework availability on iOS 16 and ensure WidgetKit is absent from the host. Check launch sizing and icon on device. The single 512 px PNG needs validation and is insufficient evidence of distribution readiness.
- [ ] In a separately authorized native test use a controlled trusted HTTPS fixture with dummy values. Confirm POST JSON model and latest 11 messages. Return 200 assistant text once, then 503, redirect, malformed JSON, empty content and over 1 MiB. Require no redirect or erroneous append and a retryable draft on failure.
- [ ] Stall headers and body independently. Check 30 s request and 45 s resource limits, timeout notice, Stop and dismissal cleanup. Retry immediately and release the previous reply late. Confirm no stale append or clearing of the new pending state. Check online content stays out of offline storage.
