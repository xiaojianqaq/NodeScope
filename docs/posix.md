# NodeScope 0.2 测试版 · Linux 和 macOS

## 选择与启动

在终端运行 `uname -m`。Linux 的 `x86_64` 使用 x86_64 包，`aarch64` 使用 ARM64 包。Apple 芯片 Mac 选择 AppleSilicon，Intel Mac 选择 Intel。压缩包内含对应架构的 CPython 和基础依赖。Clash Verge、Mihomo 与外部检测工具单独安装。

### Linux

支持使用 glibc 的 64 位 Linux 桌面环境。在下载目录执行以下命令，ARM64 设备将文件名替换为 `NodeScope-Linux-ARM64.tar.gz`。

```sh
tar -xzf NodeScope-Linux-x86_64.tar.gz
cd NodeScope
./NodeScope
```

程序在本机回环地址开启临时页面。如果浏览器没有自动打开，请在当前电脑的终端里查看启动链接，不要转发。点击「退出」或在原终端按 Ctrl+C 停止。只关闭标签页时正在进行的扫描和定时轮询仍会继续，空闲且页面断连约三分钟后服务会自行退出。Linux 免安装包使用浏览器界面，源码安装者也可在具备 GTK 和 WebKit 的 pywebview 环境中使用 `--desktop`。

### macOS

解压 ZIP，将 `NodeScope.app` 放入应用程序目录并打开。该测试包未使用 Apple 开发者证书签名或公证，系统可能阻止其启动。若无法打开，可以使用下方的源码运行方式，无需修改系统安全策略。应用还在解压目录时，可在该目录内执行以下命令启动本机浏览器模式。

```sh
./NodeScope.app/Contents/MacOS/NodeScope --web
```

## 首次使用

1. 在 Clash Verge 中选中并应用订阅。打开 NodeScope 后检查节点列表。
2. 在「检测设置」的「选择网站」中勾选平台，点击「安装所选组件」。下载和运行前都会核对 SHA-256。仅做出口回显时无需额外组件。
3. 先检查少量节点，核实双栈与地区结果，再运行全部节点。并发默认 4，可以从 1 到 8 调整。
4. 入口路径使用 traceroute，逐跳丢包使用 mtr。缺少这些可选工具时会单独显示原因。路径只反映本机到节点入口，无法测得代理服务器的真实回程。

## 命令行

Linux 在解压目录运行下列命令。macOS 将 `./NodeScope` 换成 `./NodeScope.app/Contents/MacOS/NodeScope`。

```sh
./NodeScope --version
./NodeScope --install UnlockTests
./NodeScope --doctor
./NodeScope --scan --ids 1 --family 4 6 --sites Gemini OpenAI Netflix NetflixCDN
./NodeScope --scan --workers 4
```

如使用非默认目录，`NODESCOPE_VERGE_HOME` 指向包含 `clash-verge.yaml` 的文件夹，`NODESCOPE_CORE` 指向可信内核可执行文件。TUN 模式仅使用可确认的有效接口。多个同优先级物理出口并存时，可设置 `NODESCOPE_INTERFACE` 指定已启用的接口。工具不更改系统路由和当前策略。

## 源码与构建

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
python -m nodescope --web
python -m unittest discover -s tests
python scripts/build_posix.py
```

使用 Python 3.11 或更新版本。macOS 若需原生 GUI，安装 `python -m pip install ".[desktop]"` 后执行 `python -m nodescope --desktop`。构建脚本按 `scripts/runtime-lock.json` 下载和验证运行时及平台依赖。`--target` 支持 linux-amd64、linux-arm64、darwin-amd64 和 darwin-arm64。可通过 `--cache` 指定缓存，配合 `--offline` 仅使用已缓存的文件。脚本不执行外来平台的二进制文件。
