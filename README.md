# NodeScope · 节点纯净度检测

本地读取 Clash Verge 的当前订阅，对不同节点并发检测 IPv4、IPv6 出口和跨国平台地区。桌面界面和命令行共用同一套调度器。检测结果保存在本机，支持 HTML、CSV、TXT 和 JSON。

**0.2.0 Beta 1 · [MIT](LICENSE)**　适合使用 Clash Verge Rev 的桌面用户。软件不提供代理节点。批量扫描需要你在自己的设备上安装 Clash Verge Rev、应用订阅，并能使用 Mihomo 内核。外部检测工具按需下载和校验。

## 选择版本

| 环境 | 可用范围 |
| --- | --- |
| Windows x64 | 桌面界面需要 WebView2，支持本机浏览器和命令行模式 |
| Linux x86_64 / ARM64 | 面向 glibc 系统，使用本机浏览器或命令行。已在两种架构的虚拟机中通过离线测试 |
| macOS Intel / Apple Silicon | 实验性支持。应用包已检查架构和资源，尚缺实机验证，未使用 Apple 开发者证书签名或公证 |

前往 [下载页面](https://github.com/xiaojianqaq/NodeScope/releases) 选择与系统和处理器对应的运行包。运行包已包含 Python，源码压缩包需要另行安装 Python。

| 下载文件 | 启动方法 |
| --- | --- |
| `NodeScope-Windows-x64.zip` | 解压到可写目录，打开 `NodeScope.exe` |
| `NodeScope-Linux-x86_64.tar.gz` 或 `NodeScope-Linux-ARM64.tar.gz` | 解压后进入 NodeScope 目录，在终端运行 `./NodeScope` |
| `NodeScope-macOS-AppleSilicon.zip` 或 `NodeScope-macOS-Intel.zip` | 解压后打开 `NodeScope.app`。如果系统拦截，可按下方说明从源码启动 |

下载后可对照同一版本的 `SHA256SUMS.txt` 校验文件。参见 [Linux 和 macOS 使用说明](docs/posix.md)。

首次使用请先试一个节点。不同网络、地区、服务账号和时间可能得到不同结果。报告中的平台地区来自 UnlockTests，检测结果无法保证账号一定可用。请勿公开订阅文件、报告或带有节点信息的截图。

## 从源码运行

下载并解压源码，在含 `pyproject.toml` 的目录中执行命令。推荐使用 Python 3.12，最低版本为 3.11。

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[desktop]"
.\.venv\Scripts\python.exe -m nodescope
```

### Linux 和 macOS 终端

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m nodescope --web
```

### 开始检测

1. 点击「检测项目」，可选择默认的 41 项，也可以只选 Gemini、ChatGPT、Netflix 和 Netflix CDN。
2. 首次使用点击「安装所选组件」，确认后从清单中的 GitHub 地址下载。也可用下方的本地导入命令。仅检测出口无需安装 UnlockTests。
3. 先选一两个节点点击「检测所选」。确认结果后再点击「检测全部」。并发默认 4，范围为 1 到 8。遇到限流或大量超时，可降低并发。
4. 通过「报告目录」查看本轮文件。HTML 可离线打开。若开启定时轮询，程序会在本轮保存后等待设定时间，再重新读取订阅。

### 无界面运行

只用命令行时，激活虚拟环境后安装 `python -m pip install .`。下列命令均在已激活的环境中运行。

```console
python -m nodescope --help
python -m nodescope --install UnlockTests
python -m nodescope --doctor
python -m nodescope --scan --ids 1 2 --family 4 6 --sites Gemini OpenAI Netflix NetflixCDN
python -m nodescope --scan --workers 4
python -m nodescope --scan --live --family 4
python -m nodescope --scan --echo-only
```

`--scan` 默认检测所有订阅节点。`--live` 使用当前 Clash 的无认证本地混合端口或 HTTP 端口，遵循现有分流规则。`--doctor` 只核验组件，不读取订阅或发起检测。UnlockTests 缺失时它返回 1，其余可选组件单独列出。扫描退出码 0 表示任务和报告流程已完成，各平台结果需查看报告。

如需本机诊断，显式选择相应组件。测速可能消耗较多流量。

```console
python -m nodescope --install securityCheck
python -m nodescope --scan --local securityCheck
```

### 复用本地组件

对已经持有的可信发布文件，按 [清单](src/nodescope/components/manifest.json) 的 `file` 字段命名，使用 `--source` 从同一个目录导入。该操作只读取指定组件，不扫描其他目录。以下路径仅为示例。

```powershell
python -m nodescope --install UnlockTests securityCheck --source "D:\tools\verified"
```

程序在安装和执行前核对 SHA-256，拒绝摘要变化的文件。安装不会替换已有文件。如果上游滚动发布的文件已经变化，请使用匹配的旧版本或等待清单更新。不要关闭校验。

## 如何看报告

| 字段 | 含义 |
| --- | --- |
| 出口回显 | 在采样时观察到的公网地址。动态出口可能随目标变化 |
| Region | UnlockTests 返回的服务地区。空白表示组件未提供地区 |
| CDN | 内容分发节点或区域代码，单独记录 |
| 状态 | 保留可用、受限、超时等原始状态。无法确认出口时会注明跳过的协议 |
| 本机诊断 | securityCheck、测速、三网等从本机发起，结果受系统路由和 TUN 影响 |
| 节点入口路由 | 本机到选中节点入口的路径，无法推断代理服务器的真实回程 |

批量检测为每个节点启动独立的 Mihomo 进程，不切换 Clash 的当前策略。TUN 已启用但找不到物理出口时会停止，避免重复代理。「测当前 Clash」可能让不同网站走不同出口，此模式的 v4 / v6 表示请求模式。

## 文件位置

默认数据根目录在 Windows 为 `%LOCALAPPDATA%\NodeScope`，在 macOS 为 `~/Library/Application Support/NodeScope`，在 Linux 为 `$XDG_DATA_HOME/nodescope` 或 `~/.local/share/nodescope`。子目录 `components` 存放已校验的工具（Linux 和 macOS 按系统架构分目录），`reports` 存放报告，`settings/workers.txt` 只保存桌面并发数。

| 配置 | 用途 |
| --- | --- |
| `NODESCOPE_DATA_DIR` | 指定数据根目录的绝对路径 |
| `NODESCOPE_COMPONENT_DIR` | 指定组件目录的绝对路径，可直接复用已验证的组件 |
| `NODESCOPE_VERGE_HOME` | 指向含 `clash-verge.yaml` 的目录 |
| `NODESCOPE_CORE` | 指向可信 Mihomo 可执行文件 |
| `--out` | 为本次任务单独指定报告目录 |

仍兼容旧版的 `NODECHECK_HOME` 和 `NODECHECK_CORE`。报告包含节点名称、出口 IP、平台结果及所选本机诊断内容，分享前请脱敏。检测请求会访问外部服务，详见 [隐私说明](SECURITY.md)。

## 开发与打包

```console
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
python scripts/source_archive.py --check
python scripts/source_archive.py
```

最后一条命令按文件白名单生成 `dist/NodeScope-source.zip`。在 Windows 上构建桌面程序时使用 `python -m pip install ".[desktop,packaging]"` 和 `python scripts/build_windows.py`，产物在 `dist/NodeScope.exe`。桌面程序不内置检测组件。

阅读 [架构与移植说明](docs/architecture.md)、[开发指南](CONTRIBUTING.md) 和 [第三方组件说明](THIRD_PARTY.md)。项目尚未发布到软件包仓库，请从本地目录安装。
