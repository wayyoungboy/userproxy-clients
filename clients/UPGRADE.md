# 升级已有 Mihomo 实例

本仓库独立发布客户端并提供[完整 Docker 服务](../DEPLOY.md)；不需要克隆或同步 GitLab 仓库。升级已有实例时保留原配置，按实例的实际安装方式替换内核。

## 下载安装包

从 [Releases](https://github.com/wayyoungboy/userproxy-clients/releases/tag/clients-2026.12.09) 下载对应平台的包和 `SHA256SUMS`。私有仓库需要有权限的 GitHub 账号。

- Linux amd64：较新的独立内核为 `mihomo-v1.19.34-jisu.2-linux-amd64.zip`，适合替换 v1.19.32 等较新实例。
- 其他系统和架构：不带版本号的 `mihomo-*.zip` 为 v1.19.26-jisu.1，升级前应确认原配置没有使用它不支持的新功能。
- FlClash 使用对应系统的安装包，其内核由客户端管理。

已安装并登录 GitHub CLI 的 Linux amd64 机器可下载并校验：

```bash
mkdir -p userproxy-upgrade
cd userproxy-upgrade
gh release download clients-2026.12.09 \
  --repo wayyoungboy/userproxy-clients \
  --pattern mihomo-v1.19.34-jisu.2-linux-amd64.zip \
  --pattern SHA256SUMS
sha256sum --ignore-missing --check SHA256SUMS
unzip mihomo-v1.19.34-jisu.2-linux-amd64.zip -d package
chmod +x package/mihomo package/jisu-config
./package/mihomo -v
```

## 保留配置再替换内核

1. 记录实例的服务名、启动参数、配置目录和当前版本；备份配置、启动文件及旧内核。Docker 实例还要保留原镜像和 Compose 文件。
2. 用新内核检查原配置，例如 `./package/mihomo -t -d /原配置目录 -f /原配置目录/config.yaml`。检查通过后再替换；检查失败则保留旧实例。
3. 原生服务替换实际启动的可执行文件。Docker 实例需要创建包含新内核的镜像，并让原 Compose 服务使用它；保留配置挂载、端口、启动参数、权限和重启策略。
4. 启动后确认版本为 `v1.19.34-jisu.2`，核对端口、密码、分组及当前选择，再通过实际代理访问 HTTPS 网站。失败时恢复备份的内核或镜像与启动文件。

这次升级只替换内核，不运行 `setup.sh --refresh` 或 `jisu-config`，避免重新生成节点、分组和规则。需要修订订阅获取流程时，单独处理。

极速 VLESS 节点必须保留 `version: 255` 和整数 `uid`；极速 AnyTLS 节点必须保留整数 `uid`。不要把 UID 转成小数或删除。普通协议沿用原配置。

不同实例的安装路径和 Docker 配置不同；上面的配置检查路径需要换成实际路径。配置检查不启动代理，之后仍需实测出口；UDP、TUN 和长期稳定性未做全面验证。
