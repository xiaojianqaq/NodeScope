# 开发指南

在项目根目录使用 Python 3.11 或 3.12 的独立虚拟环境。所有离线测试都使用临时目录和虚构数据。运行测试无需 Clash Verge、真实订阅、GitHub 凭据或平台账号。

```console
python -m pip install -e ".[dev]"
ruff check src tests scripts
ruff format --check src tests scripts
node --check src/nodescope/assets/region.js
python -m unittest discover -s tests -v
python scripts/source_archive.py --check
```

Windows 界面验证需要额外安装 `.[desktop]`。以下三个命令使用模拟订阅和测试结果，在隐藏窗口中分别检查桌面主界面、本机浏览器界面及离线报告。

```console
python scripts/smoke_windows.py
python scripts/smoke_windows.py --web
python scripts/smoke_windows.py --report
```

## Linux 和 macOS 版本验证

构建后用 `python scripts/check_posix.py` 检查默认输出目录。测试会核对本地源码、架构、执行权限、依赖清单及 macOS 应用信息。只构建一个平台时，给构建和检查脚本传入同一个 `--target`。手动运行 GitHub Actions 的 Source checks 工作流还会在 Linux 和 macOS 运行器上解压并运行与主机架构匹配的包。工作流不上传产物。

## 修改约定

- 核心代码只依赖标准库和同层模块。通过 `core/ports.py` 声明外部操作，在 `wiring.py` 装配。CLI 导入不能依赖图形环境。
- 修改地址族、平台结果、补测或取消逻辑时，补充能够复现行为的离线测试。测试不访问真实网站，不读取系统订阅。
- 更换组件时先核对来源、版本、目标架构及 SHA-256，再更新清单。输出格式变动时同步核对解析器、测试和版本展示。
- 新增文件时同步更新 `scripts/source_archive.py` 的文件白名单。如有新增资源，请在干净环境验证 wheel 和 Windows 桌面包均可加载。
- 提交前检查 `git diff --cached`。不要提交真实节点、个人路径、账号、截图、构建产物和实际检测结果。

## 发布准备

项目采用 [MIT 许可证](LICENSE)。提交前核对新增依赖的许可及来源。生成源码包后，在另一目录解压、安装、执行离线测试。已准备 Git 索引时，可用 `python scripts/source_archive.py --check --tracked` 核对跟踪文件。默认工作流只有检查任务，不会创建 Release 或发布软件包。
