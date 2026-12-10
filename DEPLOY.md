# 只使用 GitHub 部署极速代理服务

本仓库提供完整源码、定制服务端内核、初始化工具、每小时节点更新和管理面板。部署不需要访问 GitLab；两个仓库各自维护，禁止配置镜像推送或自动互相覆盖。

## 给 Agent 的任务说明

可以直接把以下内容交给另一位 Agent，并提供目标机器连接方式、私有仓库权限和自己的订阅地址或极速账号：

> 只使用 git@github.com:wayyoungboy/userproxy-clients.git 部署。先检查系统、CPU、已有 Mihomo 实例、配置挂载、端口和磁盘空间。已有服务按 clients/UPGRADE.md 升级并保留配置；新机器按 DEPLOY.md 使用 Docker 部署。默认使用 v1.19.34-jisu.2 极速内核，允许局域网连接，为代理和 API 配置独立密码。使用本仓库自带的定时更新容器，不因测速失败删除节点，各地区使用 url-test 自动测速和选择。完成后核对版本、管理 API、代理 HTTPS 请求与更新日志；报告地址、端口、凭据文件位置和备份。不要把账号、订阅、节点凭据或运行数据提交到仓库，不要访问、推送或修改 GitLab。

## 新机器安装

需要 Linux Docker Engine / macOS 或 Windows 的 Docker Desktop（Linux 容器）、Docker Compose v2、Bash，以及私有仓库读取权限。Windows 从 WSL / Git Bash 运行脚本。首次构建需要下载 Go 依赖和 Alpine 软件包，不需要宿主机 Python 或 Go。

```bash
git clone git@github.com:wayyoungboy/userproxy-clients.git
cd userproxy-clients
./setup.sh
```

输入自己的极速账号与密码。脚本构建定制内核，保留所有获取到的节点，生成地区分组，然后启动代理、面板和定时更新容器。账号保存到 `data/account.private.json`（权限 `600`），用于自动更新；该目录已被 Git 排除。

`setup.sh` 会隐藏密码输入。账号密码不要出现在命令参数或聊天日志中。

## Agent 非交互安装

如果已有 Clash YAML 订阅，直接编辑本机 `.env`：

```bash
SUBSCRIPTION_URL='自己的完整 HTTPS 订阅地址（含 token）'
```

然后运行 `./setup.sh`，无需输入极速账号。订阅地址仅保存在机器的 `.env` 中，不要提交到仓库。此模式会下载全部节点、按地区自动选择，首次采用订阅中的业务分组和规则；后续保留本机规则。需要静态 Clash YAML，包含 `proxies`、`proxy-groups` 和 `rules`；动态 providers 需要单独迁移。

没有订阅地址时，可以使用账号模式：

通过目标机器已有的安全渠道提供一个权限 `600` 的 JSON 文件：

```json
{"account":"自己的极速邮箱","password":"自己的极速密码"}
```

```bash
./setup.sh --account-file /安全位置/jisu-account.json
```

脚本从文件读取账号，经容器标准输入传递，不将密码放到命令参数或日志中。账号会保存为本部署的数据文件；原始临时文件可在成功部署后自行删除。已有 `data/config.yaml` 会保留主机设置、分组和规则，使用本次获取的全部节点更新。

不要把其他用户的配置、账号、节点或 API 密钥复制到新机器。每位用户使用自己的账号、配置与端口。

## 访问与验证

默认允许局域网访问：

| 用途 | 默认地址 | 凭据 |
| --- | --- | --- |
| HTTP / SOCKS5 代理 | `服务器IP:14869` | `.env` 的 `PROXY_USERNAME` / `PROXY_PASSWORD` |
| 面板 | `http://服务器IP:14871` | 在设置页填写后端与管理密钥 |
| 管理 API | `http://服务器IP:14870` | `.env` 的 `CONTROLLER_SECRET` |

修改端口或监听地址时，编辑 `.env`，再运行 `docker compose up -d`。API 密钥通过 `Authorization: Bearer <管理密钥>` 提供；直接打开未带密钥的 API 返回 `401` 属于正常情况。面板后端填写 API 地址，页面地址中的 `#/setup` 属于前端路由。

使用已有配置时，实际代理认证与 API 密钥以 `data/config.yaml` 为准，脚本不会覆盖它们。反向代理、自定义 HTTPS 域名或 `/api/` 前缀由目标机器现有 Web 服务配置，本仓库默认提供上表的直接访问地址。

```bash
docker compose exec mihomo /mihomo -v
docker compose run --rm --no-deps -T updater check
docker compose logs --tail 30 updater
```

`check` 通过正式代理请求 HTTPS，并访问带密钥的控制 API。需要从局域网其他机器再验证监听和防火墙。运行期间不要使用面板的官方内核升级功能覆盖极速内核。

## 自动更新与失败处理

`updater` 容器每小时运行一次，也可手动更新：

```bash
./setup.sh --refresh
# 只检查候选节点和配置，不应用：
docker compose exec -T updater python3 /app/manage.py refresh --dry-run
```

每轮从 `SUBSCRIPTION_URL` 获取订阅，或通过账号获取 App 出国线路。保留全部返回的节点与 VLESS 255 / AnyTLS UID，不根据测速结果删除节点。地区组使用 `url-test`，每 300 秒自动测速并选择可用线路；地区来自订阅标注和节点名，不代表实测出口国家。首次配置需要 GeoIP 数据库时，仅为数据库下载选择临时出口，仍保留全部节点。

更新保留端口、密码、API 密钥、面板设置、已有分组和规则；节点列表使用本次获取的全部节点。普通协议仍由内核支持，手工维护的节点或动态 provider 配置应在迁移前单独检查，避免订阅刷新覆盖它们。没有可用节点的旧地区组显示 `REJECT`，不会悄悄走其他国家。

订阅下载失败或配置无效时保留原配置；新配置校验、重载或正式代理检查失败时回滚。原选择仍存在时保留；原节点从订阅移除后选择该分组中的可用成员。

- 更新结果：`data/update-state/status.json`
- 节点延迟与可用性：由内核自动测试，在管理面板中查看
- 自动备份：`data/update-state/apply/backups/`
- 未完成事务：`data/update-state/apply/pending.json`，下次更新先恢复

更新结果和备份可能包含私有节点信息，不要上传。首次部署通过内核配置校验后才会写正式配置；已有实例升级仍需先做机器级备份。

## 已有其他安装方式的实例

先阅读[旧实例升级说明](clients/UPGRADE.md)。不要直接把这个仓库的 Compose 文件覆盖到另一套运行中的服务。

希望迁入本仓库管理时，应由 Agent 先备份并核对原配置、数据目录、容器端口、主机端口和服务名，再选择空闲目录与端口；每台机器单独验证。保留原实例以便回退，确认新服务可用后再切换客户端。

## 本地检查

```bash
python3 -m unittest discover -s server -v
bash -n setup.sh custom-mihomo/build-standalone.sh
```

Docker 构建也会运行内核协议测试、账号工具测试和上述更新逻辑测试。HTTPS 连通性检查不等于带宽、UDP、TUN 或长期稳定性测试。
