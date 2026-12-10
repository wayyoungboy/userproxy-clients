#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/bin" "$WORK/data"
cp "$ROOT/setup.sh" "$ROOT/.env.example" "$WORK/"
printf '{"test":"preserve existing config"}\n' > "$WORK/data/config.yaml"
cat > "$WORK/bin/docker" <<'DOCKER'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$TEST_DOCKER_LOG"
DOCKER
chmod +x "$WORK/bin/docker"
export TEST_DOCKER_LOG="$WORK/calls"
export PATH="$WORK/bin:$PATH"
bash "$WORK/setup.sh" >/dev/null
source "$WORK/.env"
[[ ${#PROXY_PASSWORD} -eq 48 && ${#CONTROLLER_SECRET} -eq 48 ]]
[[ "$PROXY_PASSWORD" != "$CONTROLLER_SECRET" && "$BIND_ADDRESS" == 0.0.0.0 ]]
first_password="$PROXY_PASSWORD"
first_secret="$CONTROLLER_SECRET"
bash "$WORK/setup.sh" >/dev/null
source "$WORK/.env"
[[ "$PROXY_PASSWORD" == "$first_password" && "$CONTROLLER_SECRET" == "$first_secret" ]]
[[ $(grep -c '^PROXY_PASSWORD=' "$WORK/.env") -eq 1 ]]
[[ $(grep -c '^CONTROLLER_SECRET=' "$WORK/.env") -eq 1 ]]
grep -q 'preserve existing config' "$WORK/data/config.yaml"
grep -q 'compose up -d' "$WORK/calls"
[[ $(stat -c %a "$WORK/.env") == 600 ]]
if bash "$WORK/setup.sh" --unknown >/dev/null 2>&1; then echo 'accepted invalid option' >&2; exit 1; fi
printf 'setup smoke checks passed\n'
