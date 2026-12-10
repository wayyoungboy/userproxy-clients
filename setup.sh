#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
mode=setup
account_file=''
while [[ $# -gt 0 ]]; do
  case "$1" in
    --refresh) mode=refresh; shift ;;
    --account-file)
      [[ $# -ge 2 ]] || { echo '--account-file 需要一个 JSON 文件路径。' >&2; exit 1; }
      account_file="$2"; shift 2 ;;
    *) echo '用法: ./setup.sh [--refresh] [--account-file /安全位置/account.json]' >&2; exit 1 ;;
  esac
done
command -v docker >/dev/null || { echo '请先安装并启动 Docker 和 Docker Compose v2。' >&2; exit 1; }
docker compose version >/dev/null
mkdir -p data
chmod 700 data
if [[ ! -f .env ]]; then cp .env.example .env; fi
source .env

set_value() {
  local key="$1" value="$2" file line found=false
  file="$(mktemp .env.XXXXXX)"
  while IFS= read -r line || [[ -n "$line" ]]; do
    if [[ "$line" == "$key="* ]]; then
      printf '%s=%q\n' "$key" "$value" >> "$file"; found=true
    else printf '%s\n' "$line" >> "$file"; fi
  done < .env
  if [[ "$found" == false ]]; then printf '%s=%q\n' "$key" "$value" >> "$file"; fi
  mv "$file" .env
}
[[ -n "${PROXY_PASSWORD:-}" ]] || set_value PROXY_PASSWORD "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
[[ -n "${CONTROLLER_SECRET:-}" ]] || set_value CONTROLLER_SECRET "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
set_value LOCAL_UID "$(id -u)"
set_value LOCAL_GID "$(id -g)"
chmod 600 .env
source .env

if [[ "$mode" == refresh && -z "$account_file" ]]; then
  docker compose exec -T updater python3 /app/manage.py refresh
  exit
fi
if [[ -n "$account_file" && -n "${SUBSCRIPTION_URL:-}" ]]; then echo '请选择订阅地址或账号文件其中一种来源。' >&2; exit 1; fi
if [[ -n "$account_file" && ! -r "$account_file" ]]; then echo '无法读取账号文件。' >&2; exit 1; fi
if [[ ! -s data/config.yaml && ! -s data/account.private.json && -z "$account_file" && -z "${SUBSCRIPTION_URL:-}" && ! -t 0 ]]; then
  echo '非交互初始化请用 --account-file 指定包含 account、password 的私有 JSON 文件。' >&2; exit 1
fi

fresh_config=false
[[ -s data/config.yaml ]] || fresh_config=true
docker compose build mihomo
docker compose stop updater
run_manager() {
  docker compose run --rm --no-deps -T --user "$(id -u):$(id -g)" --entrypoint python3 mihomo /app/manage.py "$@"
}
if [[ -n "${SUBSCRIPTION_URL:-}" ]]; then
  run_manager init
elif [[ -n "$account_file" ]]; then
  run_manager init --account-stdin < "$account_file"
elif [[ -s data/account.private.json ]]; then
  run_manager init
elif [[ -t 0 ]]; then
  docker compose run --rm --no-deps --user "$(id -u):$(id -g)" --entrypoint python3 mihomo /app/manage.py init --prompt-account
else
  echo '保留已有配置；配置极速账号后才能自动获取新节点。' >&2
fi
read -r core_proxy_port core_api_port < <(run_manager ports)
set_value CORE_PROXY_PORT "$core_proxy_port"
set_value CORE_API_PORT "$core_api_port"
docker compose run --rm --no-deps -T mihomo -d /config -t
docker compose up -d mihomo metacubexd
# Keep hourly retries available even if the immediate refresh fails.
trap 'docker compose up -d updater >/dev/null 2>&1 || true' EXIT
if [[ "$fresh_config" == false && ( -s data/account.private.json || -n "${SUBSCRIPTION_URL:-}" ) ]]; then
  docker compose run --rm --no-deps -T updater refresh
fi
# The core starts asynchronously; check through its real listener before reporting success.
healthy=false
for attempt in 1 2 3; do
  if docker compose run --rm --no-deps -T updater check; then healthy=true; break; fi
  sleep 2
done
[[ "$healthy" == true ]] || { echo '正式代理实测失败，请检查日志和 data/update-state/status.json。' >&2; exit 1; }
docker compose up -d updater
trap - EXIT
printf '\n已启动极速内核与每小时节点更新。\n'
printf 'HTTP/SOCKS5 代理端口: %s\n面板端口: %s\n管理 API 端口: %s\n' "${PROXY_PORT:-14869}" "${PANEL_PORT:-14871}" "${API_PORT:-14870}"
printf '代理密码与管理密钥在 .env，节点配置在 data/config.yaml。\n'
printf '订阅地址或极速账号仅保存在本机私有文件，用于自动更新；不要提交或分享。\n'
