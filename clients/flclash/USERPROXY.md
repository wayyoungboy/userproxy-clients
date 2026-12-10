# FlClash 定制版

包含完整 Flutter 客户端、自己的 Mihomo 内核和 prism_ui 源码，不需要另外拉取子模块。内核基于 FlClash 原有分支，增加极速 App 的 VLESS 255 / AnyTLS UID；常规协议保留。

## 使用

1. 在仓库根目录运行 `./setup.sh`，使用自己的极速账号初始化配置。
2. 在 FlClash 的配置页面，从文件导入生成的 `data/config.yaml`。
3. 选择配置和节点，再启动代理。开启局域网共享时，检查 FlClash 设置中的允许局域网、代理端口和访问认证。

更新客户端请从本仓库获取；使用原版 FlClash 的内置更新可能覆盖定制内核。

也可以导入自己已有的常规 Mihomo 订阅。App 节点中的 `version: 255`、`uid` 不要删掉。

## 下载与构建

现成安装包可从 [Releases](https://github.com/wayyoungboy/userproxy-clients/releases/tag/clients-2026.12.09) 下载。需要自己构建时，使用下面的入口。

GitHub 仓库的 Actions → **Build clients** → **Run workflow**，选择 `flclash` 或 `all`。成功后在该次运行的 Artifacts 下载：

| 平台 | 产物 |
| --- | --- |
| Windows x64 | 安装程序、便携 ZIP |
| Linux x64 | DEB、RPM、AppImage |
| macOS Apple Silicon / Intel | 各自的 DMG |
| Android | arm64、armv7、x86_64、通用 APK |

Linux 的 AppImage 下载后先执行 `chmod +x <文件名>.AppImage`。

工作流只手动触发，不会每次推送都打包。安装包没有开发者代码签名或 Apple 公证。Android 未配置发布签名时使用开发签名和 `.dev` 包名；不同构建的签名可能不同，升级时可能需要先备份配置并卸载旧版。

本地需要 Flutter 3.50.1、Go 1.27.1、Rust stable；Android 另需 JDK 17 / SDK / NDK r28c。Windows / macOS / Linux 的包在对应系统构建。进入本目录后：

```bash
flutter pub get
make core-check core-test
# 在对应系统执行其中一个；Android 可以在 Linux 构建
make package-windows
make package-macos
make package-linux
make package-android
```

产物位于本目录 `dist/`。调试启动使用 `make run`，它开启 SAFE_MODE，避免修改开发机器的代理和 VPN。

来源及固定提交见 `USERPROXY-UPSTREAM.json`；核心差异见 `userproxy-core.patch`。遵循原项目及内核各自的 LICENSE。
