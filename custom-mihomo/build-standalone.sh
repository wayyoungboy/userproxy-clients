#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
SOURCE="$ROOT/../clients/flclash/core/Clash.Meta"
DIST="$ROOT/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
VERSION=v1.19.34-jisu.2
TARGET_OS="${GOOS:-linux}"
TARGET_ARCH="${GOARCH:-$(go env GOARCH)}"
SUFFIX=''
if [ "$TARGET_OS" = windows ]; then SUFFIX='.exe'; fi
mkdir -p "$DIST"
python3 "$ROOT/standalone-overlay.py" "$SOURCE" "$WORK"
cd "$SOURCE"
GOOS="$(go env GOHOSTOS)" GOARCH="$(go env GOHOSTARCH)" go test -p 4 -timeout 120s ./transport/vless ./transport/anytls/... ./adapter/outbound \
  -run 'TestAPKUIDFraming|TestUIDSettingsOnWire|TestJisuVlessVersionValidation'
CGO_ENABLED=0 GOOS="$TARGET_OS" GOARCH="$TARGET_ARCH" go build -p 4 -overlay "$WORK/overlay.json" \
  -tags with_gvisor -trimpath -buildvcs=false \
  -ldflags "-s -w -X github.com/metacubex/mihomo/constant.Version=$VERSION" \
  -o "$DIST/mihomo-$VERSION-$TARGET_OS-$TARGET_ARCH$SUFFIX" .
printf '构建完成：%s\n' "$DIST/mihomo-$VERSION-$TARGET_OS-$TARGET_ARCH$SUFFIX"
