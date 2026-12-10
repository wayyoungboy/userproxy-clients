# userproxy

定制代理客户端合集：Mihomo 和 FlClash。两者增加极速 App 的 VLESS 255 / AnyTLS UID，保留各自原有的常规协议。

| 客户端 | 源码 | 使用说明 |
| --- | --- | --- |
| Mihomo 内核 / Docker 服务 | `custom-mihomo/source/` | [客户端说明](clients/MIHOMO.md)，Docker 快速开始见下文 |
| FlClash 图形客户端 | `clients/flclash/`，含内核和 UI 依赖源码 | [安装、导入与四平台构建](clients/flclash/USERPROXY.md) |

本仓库独立维护 Mihomo、FlClash 客户端与完整 Docker 服务部署。安装与更新不依赖 GitLab；两个仓库不自动同步，不互相推送或覆盖。账号密码和私有节点配置只保存在用户自己的机器上。

已构建的预览客户端可从 [Releases](https://github.com/wayyoungboy/userproxy-clients/releases/tag/clients-2026.12.09) 下载，包含各平台安装包和校验文件。

升级已有 Linux amd64 实例时，选择 `mihomo-v1.19.34-jisu.2-linux-amd64.zip`，并按[旧实例升级说明](clients/UPGRADE.md)保留原配置。其他不带版本号的 Mihomo ZIP 是 v1.19.26-jisu.1。

GitHub Actions 的 **Build clients** 可手动构建 Mihomo 的 Windows / macOS / Linux 可执行文件，以及 FlClash 的 Windows / Android / macOS / Linux 安装包。产物从相应运行的 Artifacts 下载；构建结果以该次运行状态为准。

仓库根目录提供 v1.19.34-jisu.2 Docker 服务、账号初始化、保留全部节点、地区自动选择和每小时自动更新。默认允许局域网访问，并为代理和管理 API 设置独立密码。完整步骤和可直接交给 Agent 的说明见 [DEPLOY.md](DEPLOY.md)。

使用订阅地址时，在本机 `.env` 设置 `SUBSCRIPTION_URL`，无需极速账号；从旧 oci/nidongde 迁移见 [MIGRATE.md](MIGRATE.md)。

## 开始使用

需要 Docker、Docker Compose v2、Bash，以及本仓库的访问权限。首次构建需要联网下载基础镜像和 Go 依赖，不需要在宿主机安装 Go。默认通过 goproxy.cn 下载 Go 依赖，可在 `.env` 修改 `GOPROXY`；仍使用 Go 模块校验。

```bash
git clone git@github.com:wayyoungboy/userproxy-clients.git
cd userproxy-clients
./setup.sh
```

按提示输入自己的极速账号和密码。密码不会回显；账号保存在本机私有文件（权限 600），用于每小时自动获取 App 线路、更新地区自动选择组和安全应用配置。首次构建会运行协议测试。已有配置保留端口、密码、业务分组和规则；更新节点使用 `./setup.sh --refresh`。

当前适配极速 APK 2.1.5 的接口。需要有效账号及可用套餐；后端改变协议时需要更新客户端。

## 局域网连接

以下端口默认监听 `0.0.0.0`。将 `<服务器IP>` 替换为运行 Docker 的机器的局域网 IP。

| 用途 | 地址 | 验证方式 |
| --- | --- | --- |
| HTTP / SOCKS5 代理 | `<服务器IP>:14869` | `.env` 中的 `PROXY_USERNAME` / `PROXY_PASSWORD` |
| 网页面板 | `http://<服务器IP>:14871` | 打开后配置后端 API |
| 管理 API | `http://<服务器IP>:14870` | `.env` 中的 `CONTROLLER_SECRET` |

首次自动生成的代理密码、管理密钥在本机 `.env`。在网页面板填写上述 API 地址和管理密钥即可。客户端的 SOCKS5 建议使用远端解析 DNS 的 `socks5h` 模式。

如需换端口，编辑 `.env` 的 `PROXY_PORT`、`API_PORT`、`PANEL_PORT`，然后运行 `docker compose up -d`。只供本机使用时，将 `BIND_ADDRESS` 改成 `127.0.0.1`。局域网设备还需要能通过服务器防火墙访问这些端口，不要把服务直接映射到公网。

Google / Antigravity 域名默认走美国分组；在面板中可选美国节点。其他流量默认也优先美国分组，可在 `PROXY` 中改选。私有网段和本地地址直连。节点服务器的域名使用系统 DNS 解析，避免通用 DNS 返回不同线路地址。

本机有 `agy` 时，可临时使用代理验证；下面的命令不会修改全局代理设置：

```bash
source .env
proxy="http://${PROXY_USERNAME}:${PROXY_PASSWORD}@127.0.0.1:${PROXY_PORT}"
HTTP_PROXY="$proxy" HTTPS_PROXY="$proxy" ALL_PROXY="$proxy" command agy -p '只回复 OK'
```

## 日常操作

```bash
# 更新全部节点和地区自动选择组；旧配置会自动备份
./setup.sh --refresh

# 查看内核版本和运行日志
docker compose exec mihomo /mihomo -v
docker compose logs --tail 50 mihomo

# 重启或停止服务（停止不会删除配置）
docker compose restart mihomo
docker compose down
```

配置在 `data/config.yaml`，使用 JSON 写法以保留 UID 和 short-id 的精确值，Mihomo 可以直接读取。定时更新保留业务分组和规则，失败会回滚，状态和备份在 data/update-state/。独立旧版生成器仍会重新生成配置并保留 `config.yaml.bak.*`。

`.env`、`data/` 和构建产物已从 Git 排除。不要提交账号密码、订阅地址、节点 UUID、节点密码或运行日志；极速账号密码与本机代理密码不是同一个东西。

## 源码与本机构建

- `custom-mihomo/source/`：旧版定制源码及 Go 模块校验文件；Docker 新版使用仓库内置的 clients/flclash/core/Clash.Meta。
- `custom-mihomo/source/cmd/jisu-config/`：服务器发现、加密登录、线路获取和配置生成工具。
- `custom-mihomo/jisu.patch`：相对上游 v1.19.26 的核心协议补丁。
- `custom-mihomo/Dockerfile`：构建 v1.19.34-jisu.2 独立服务与账号工具，最终镜像不包含 Go 编译器。
- `server/`：账号/订阅获取、地区自动选择、定时更新与回滚；不访问 GitLab。
- `custom-mihomo/build.sh`：有 Go 1.26 的机器上，可直接构建 Linux 可执行文件和源码包。
- `custom-mihomo/build-standalone.sh`：从已内置的 FlClash 内核源码构建较新的独立 Mihomo v1.19.34-jisu.2，需要 Go 和 Python 3。构建时通过 Go overlay 恢复独立程序的端口初始化，FlClash 自己的启动流程保持原样。适合升级现有 v1.19.32 等较新服务端。

```bash
./custom-mihomo/build.sh
cd custom-mihomo/dist
sha256sum -c SHA256SUMS
```

VLESS 255 在配置中保留 `version: 255` 和正整数 `uid`；AnyTLS 在配置中保留正整数 `uid`。VLESS 255 把 UID 以 8 字节大端序放在 UUID 后面，AnyTLS 将 UID 放进初始 settings。未填写扩展字段时使用标准协议。

初始化工具中的固定传输参数来自 APK，用于兼容其公开客户端协议，不是用户密码或账号令牌。工具不绕过套餐或服务端认证，登录令牌只留在初始化进程内存中。部分初始化 API 沿用 App 的 HTTP 加固定参数加密，不等同于 HTTPS 的服务端认证，应在可信网络中初始化。

Docker 独立服务使用仓库内置的 Mihomo v1.19.34 定制源码，保留 `with_gvisor`；另保留 [v1.19.26 兼容版](https://github.com/MetaCubeX/mihomo/tree/v1.19.26)源码与旧制品。授权见 [LICENSE](LICENSE)。内核修改保持 GPL-3.0 许可。

Linux amd64 已完成容器构建、配置、HTTP 代理和 Antigravity 请求验证。其他架构可从源码构建，但尚未做运行验证；UDP、TUN 和长期稳定性未做全面测试。
