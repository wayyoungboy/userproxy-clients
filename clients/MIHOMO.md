# 定制 Mihomo 客户端

支持标准 Mihomo 协议，并增加极速 App 的 VLESS 255 / AnyTLS UID。

更新内核请使用本仓库提供的版本。面板直接升级到官方内核会丢失极速扩展。

已有实例请先看[升级说明](UPGRADE.md)。Linux amd64 较新的独立内核包为 `mihomo-v1.19.34-jisu.2-linux-amd64.zip`；其他不带版本号的 ZIP 为 v1.19.26-jisu.1。

仓库根目录的 `./setup.sh` 提供 v1.19.34-jisu.2 Docker 服务，保留全部节点、地区自动选择并每小时更新。账号保存在本机私有数据文件中；Agent 部署见 [DEPLOY.md](../DEPLOY.md)。Windows 和 macOS 上也可用 Docker Desktop 的 Linux 容器。

不使用 Docker 时，从 [Releases](https://github.com/wayyoungboy/userproxy-clients/releases/tag/clients-2026.12.09) 下载对应系统和 CPU 的 `mihomo-*.zip`，或从 GitHub Actions 的 `Build clients` 获取对应产物，解压后校验 `SHA256SUMS`。其中包含 `mihomo`、`jisu-config` 和许可证；Windows 文件带 `.exe`。

先用 Docker 初始化生成的 `data/config.yaml`，或使用已有兼容配置。然后运行：

```bash
# Linux / macOS 解压后先恢复可执行权限
chmod +x mihomo jisu-config
./mihomo -d ./data -t
./mihomo -d ./data
```

Windows PowerShell 使用 `./mihomo.exe -d ./data`。需要常驻时交给操作系统的服务管理器。

配置包含账号所属的私有节点凭据，只在自己的设备间传递。导入 FlClash 时选择该 YAML 文件。不要将配置上传到仓库。

`jisu-config --account <自己的邮箱> --out ./data/config.yaml` 从标准输入读取密码；需要环境变量 `PROXY_USERNAME`、`PROXY_PASSWORD` 和 `CONTROLLER_SECRET`。通常直接使用 `setup.sh` 更方便，它会自动生成这些密码并隐藏账号密码输入。
