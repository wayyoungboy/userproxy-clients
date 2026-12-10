#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
DIST="$ROOT/dist"
SOURCE="$ROOT/source"
VERSION=v1.19.26-jisu.1
TARGET_ARCH="${GOARCH:-$(go env GOARCH)}"
mkdir -p "$DIST"
cd "$SOURCE"
go test -p 4 -timeout 120s ./transport/vless ./transport/anytls/... ./cmd/jisu-config
go test -p 4 -timeout 120s ./adapter/outbound -run '^TestJisuVlessVersionValidation$'
CGO_ENABLED=0 GOOS=linux GOARCH="$TARGET_ARCH" go build -p 4 -tags with_gvisor -trimpath -buildvcs=false \
  -ldflags "-s -w -X github.com/metacubex/mihomo/constant.Version=$VERSION" -o "$DIST/mihomo-$VERSION-linux-$TARGET_ARCH" .
CGO_ENABLED=0 GOOS=linux GOARCH="$TARGET_ARCH" go build -trimpath -buildvcs=false -ldflags '-s -w' -o "$DIST/jisu-config-linux-$TARGET_ARCH" ./cmd/jisu-config
tar -czf "$DIST/mihomo-$VERSION-source.tar.gz" -C "$ROOT" source
cp LICENSE "$DIST/LICENSE"
cd "$DIST"
sha256sum "mihomo-$VERSION-linux-$TARGET_ARCH" "jisu-config-linux-$TARGET_ARCH" "mihomo-$VERSION-source.tar.gz" LICENSE > SHA256SUMS
printf '构建完成：%s\n' "$DIST"
