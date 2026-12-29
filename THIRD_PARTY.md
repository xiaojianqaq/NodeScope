# 第三方依赖与组件边界

检测项目参考 [spiritLHLS/ecs](https://github.com/spiritLHLS/ecs) 的分类。项目通过命令行调用下列独立工具。检测程序、Clash Verge、Mihomo、订阅文件和测试报告均不随本源码包分发。

| 上游项目 | 使用范围 |
| --- | --- |
| [Clash Verge Rev](https://github.com/clash-verge-rev/clash-verge-rev) | 本机运行配置、当前订阅和本地代理集 |
| [Mihomo](https://github.com/MetaCubeX/mihomo) | 隔离节点连接，使用本机安装的内核 |
| [UnlockTests](https://github.com/oneclickvirt/UnlockTests) | 跨国平台、地区分组、平台访问状态、Region 和 CDN |
| [securityCheck](https://github.com/oneclickvirt/securityCheck) | 本机 IP 风险及黑名单信息。隔离实验另用原版 Linux x86-64 组件 |
| [QEMU](https://www.qemu.org/) | 仅供本地风控实验使用，同时需要 Linux 内核、BusyBox、Python 及其运行库。详见[运行说明](docs/security-vm.md) |
| [portchecker](https://github.com/oneclickvirt/portchecker) | 本机邮件服务连通性 |
| [speedtest](https://github.com/oneclickvirt/speedtest) | 本机速度测试 |
| [basics](https://github.com/oneclickvirt/basics) | 基础环境信息 |
| [backtrace](https://github.com/oneclickvirt/backtrace) | 从本机发起的三网线路检测 |
| [nt3](https://github.com/oneclickvirt/nt3) | 从本机发起的逐跳检测 |

安装用文件名、下载地址和校验摘要在 [manifest.json](src/nodescope/components/manifest.json) 中。上游地址可能滚动更新。摘要不一致时安装会停止，维护者应独立核对发布物并复测后再修改清单。

Python 依赖由 [pyproject.toml](pyproject.toml) 声明。核心需要 PyYAML、psutil、urllib3 和 certifi。桌面额外使用 pywebview 及其系统相关依赖。Windows 桌面构建使用 PyInstaller。

Linux 和 macOS 便携包另含 [python-build-standalone](https://github.com/astral-sh/python-build-standalone) 发行的 CPython，依赖与来源由 `scripts/runtime-lock.json` 记录，内含各包随附的许可和元数据。macOS 随附 PyObjC、pywebview 和所需 Python 支持库。检测工具需另行选择安装。

NodeScope 自有代码采用 [MIT 许可证](LICENSE)。上游工具、Python 运行时和依赖库保留各自的许可证。再分发时请保留对应版本的许可和声明。
