# NodeScope · 节点纯净度检测

NodeScope 在本机读取 Clash Verge Rev 当前已应用的订阅，隔离检测代理节点的 IPv4、IPv6 出口和跨国平台访问情况。桌面界面和命令行共用同一套检测调度器，报告保存在本机，可导出 HTML、CSV、TXT 和 JSON。

**0.2.0 Beta 3 · [MIT](LICENSE)**　软件不提供代理节点。批量检测需要本机已安装 Clash Verge Rev、应用订阅，并能使用 Mihomo 内核。

## 主要功能

- 并发检测订阅节点，可单独检测选中节点，也可沿用当前 Clash 分流进行实时检测。
- 同一行并排显示 IPv4 和 IPv6 出口。节点详情保留各协议的回显记录，方便核对出口变化。
- 默认检测 41 个网站和服务，可选择特定网站或平台地区分组。结果展示可用状态、地区和 CDN 信息。
- 按需运行本机检测，包括 IP 风险、测速、电脑和网络信息、邮件服务连接、运营商线路和沿途路由。组件会按清单核对 SHA-256。
- 支持离线 HTML 报告、定时轮询、报告目录查看和命令行批量检测。

逐节点 IP 风控是附加的 Windows x64 实验功能，标准发布包不含其虚拟机运行环境。运行环境构建要求和隔离设计见[实验说明](docs/security-vm.md)。

## 下载与启动

前往 [GitHub Releases](https://github.com/xiaojianqaq/NodeScope/releases) 下载与系统和处理器对应的版本。桌面发布包包含 Python 运行时。Windows 桌面版需要 WebView2。macOS 包尚未签名或公证。

| 系统 | 下载文件 | 启动方式 |
| --- | --- | --- |
| Windows x64 | `NodeScope-Windows-x64.zip` | 解压到可写目录，打开 `NodeScope.exe` |
| Linux x86_64 | `NodeScope-Linux-x86_64.tar.gz` | 解压后运行 `./NodeScope` |
| Linux ARM64 | `NodeScope-Linux-ARM64.tar.gz` | 解压后运行 `./NodeScope` |
| macOS Apple Silicon | `NodeScope-macOS-AppleSilicon.zip` | 解压后打开 `NodeScope.app` |
| macOS Intel | `NodeScope-macOS-Intel.zip` | 解压后打开 `NodeScope.app` |

每个版本附有 `SHA256SUMS.txt`。下载后可用系统的 SHA-256 工具核对压缩包。Linux 和 macOS 的详细说明见[使用指南](docs/posix.md)。

## 第一次检测

1. 在 Clash Verge Rev 中应用订阅，然后启动 NodeScope 并检查节点列表。
2. 在主界面启用「网站解锁」。点击右上角「检测设置」可调整网站、地址族、本机检测项目和重试次数。普通发布包的节点 IP 风控入口仅在另行配置 Windows x64 实验运行环境后显示。
3. 先选一两个节点试测，再运行全部节点。默认并发为 4，可设置为 1 到 8。
4. 在报告目录查看本轮结果。HTML 报告可离线打开。启用定时轮询后，程序会等待设定时间再读取订阅并开始下一轮。

默认网站检测包含 41 个项目。查看 ChatGPT 访问情况时，在 CLI 中使用项目名 `OpenAI`。

## 命令行

源码安装后，以下命令可在项目目录或已激活的虚拟环境中运行。

```console
python -m nodescope --help
python -m nodescope --doctor
python -m nodescope --install UnlockTests
python -m nodescope --scan --ids 1 2 --family 4 6 --sites Gemini OpenAI Netflix NetflixCDN
python -m nodescope --scan --workers 4
python -m nodescope --scan --echo-only
```

`--scan` 默认扫描当前订阅中的全部节点。`--ids` 按当前列表序号选节点，`--family` 选择 IPv4、IPv6 或两者。`--live` 沿用 Clash 当前分流。`--doctor` 只检查已安装组件，不读取订阅或执行检测。仅运行本机检测时用 `--local`，例如：

```console
python -m nodescope --scan --local securityCheck
python -m nodescope --scan --local speedtest
```

securityCheck 在首次选择运行时按清单下载并验证。其他缺失组件可从「检测设置」安装，或使用 `--install` 显式安装。也可通过 `--source` 从指定本地目录导入已经核验的组件。

## 从源码运行

需要 Python 3.11 或更新版本。桌面界面安装桌面依赖。Linux 和 macOS 默认启动本机浏览器界面。

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[desktop]"
.\.venv\Scripts\python.exe -m nodescope
```

### Linux 和 macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m nodescope --web
```

## 如何看结果

主界面和离线 HTML 报告按节点显示，每个节点一行。IPv4 与 IPv6 并排展示。相同的网站结果合并显示，协议结果不同时以 v4、v6 标明。点击节点可查看完整回显、查询 IP 和检测详情。CSV 与 JSON 保留按地址族区分的明细。

Windows x64 逐节点风控实验功能按每个地址族本轮第一次有效的公网回显地址查询。出口后来变化时，详情仍保留实际查询 IP 和其他回显记录。网站地区来自 UnlockTests。各类第三方风险字段按来源展示，不合成为统一分数。

批量检测为每个节点启动独立 Mihomo 进程，不切换 Clash 当前策略组。TUN 开启但无法确认物理出口时会停止检测，避免重复代理。沿用当前 Clash 分流的 `--live` 模式可能让不同请求经过不同出口。

## 数据与隐私

报告可能包含节点名称、公网出口 IP、平台结果和本机诊断输出。分享前请先检查并脱敏。检测会访问所选平台、IP 回显服务和组件对应的第三方服务，详见[安全与隐私说明](SECURITY.md)。程序不会更新订阅或修改 Clash 的策略组。

默认数据目录为 Windows `%LOCALAPPDATA%\NodeScope`、macOS `~/Library/Application Support/NodeScope`、Linux `$XDG_DATA_HOME/nodescope` 或 `~/.local/share/nodescope`。报告保存在 `reports`，已安装组件保存在 `components`。

## 开发与构建

```console
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
python scripts/source_archive.py --check
```

Windows 桌面版可在 Windows 上构建：

```powershell
python -m pip install ".[desktop,packaging]"
python scripts/build_windows.py
```

Linux 和 macOS 的便携包使用锁定的依赖输入构建，并可通过 `scripts/check_posix.py` 校验。阅读[架构说明](docs/architecture.md)、[开发指南](CONTRIBUTING.md)和[第三方组件说明](THIRD_PARTY.md)。
