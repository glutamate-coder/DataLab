# DataLab 0.2.7 Windows 免费版构建与验收

DataLab 桌面版采用 MIT 许可证，用户自带模型服务和所需的 API 密钥。第三方模型服务可能收费。先构建并验证 Windows ZIP，再从同一份双示例 ZIP [生成安装器](windows-installer.md)。两种产物均未签名。脚本不会上传产物、发布版本或修改开发项目的模型设置。用户说明在 [windows-quickstart.md](windows-quickstart.md)，也包含在包内的 `Readme.txt`。

## 1. 构建

在 Windows 11 x64 上准备 x64 Python 3.12、Pillow、Node.js 和 npm。已测试的开发工具版本为 Python 3.12.7、Node.js 20.20.2、npm 10.8.2。以下命令在仓库根目录执行，使用已有的开发虚拟环境。新检出的仓库可改用安装了 Pillow 的 x64 Python 3.12 运行构建脚本。

```powershell
& .venv/Scripts/python.exe scripts/release.py
```

默认构建 `cc0` 双示例包，包含企鹅体重比较和纽约航班延误。公开源码中只需这两份数据。首页与自检按实际收录的内容显示，归档名和清单均标明配置。`cc0` 仅说明演示数据的筛选范围。应用代码及第三方依赖仍按各自的许可证使用。

**四示例 `all` 包仅限内部验收，禁止上传或对外分发。** 本机确有四个已审核的示例文件时，才可显式运行下列内部命令。

```powershell
& .venv/Scripts/python.exe scripts/release.py --examples all --output .local/internal-releases
```

首次构建会从 [NuGet](https://www.nuget.org/packages/Microsoft.Net.Compilers.Toolset/4.14.0) 获取固定摘要的 Roslyn 4.14.0 编译器，在临时目录将 scripts/WindowsLauncher.cs 编译为可重建的 AnyCPU 启动器。编译器不会进入发行包。构建还会从 [PyPI 的 uv 0.12.0 发行文件](https://pypi.org/project/uv/0.12.0/#files)取得指定的 Windows x64 wheel，并通过 npm 按锁文件安装前端依赖。下载缓存和 Roslyn 缓存就绪后可以加 `--offline`。在相同工作树与工具版本下，使用两个目录核对可重复性。

```powershell
& .venv/Scripts/python.exe scripts/release.py --offline --output .local/releases/a
& .venv/Scripts/python.exe scripts/release.py --offline --output .local/releases/b
```

两个控制台输出的 SHA-256 应当相同。若不一致，先确认构建期间没有人修改源码、脚本、许可文本、前端依赖和示例包。ZIP 使用固定文件顺序、时间及权限位，Python 模块、说明文件和脚本模板统一使用 LF，启动批处理使用 CRLF，已审核示例按字节原样保留。不同压缩库、npm 或 Node.js 版本可能影响摘要。

### 目标系统和架构

同一份 Windows 安装器和 ZIP 适用于 x64 和 Windows 11 ARM64。安装器检测系统原生架构，图形启动器用 IsWow64Process2 复核。拒绝 32 位 Windows 和 Windows 10 ARM64。ARM64 依靠 [Windows 11 的 x64 仿真](https://learn.microsoft.com/zh-cn/windows/arm/apps-on-arm-x86-emulation)，尚需 ARM64 真机验收。不要把该发行包标为 ARM64 原生版。

启动器按用户和系统两处注册表检测 WebView2，缺少时才取得官方 Evergreen 引导程序，校验签名和产品名后安装并复查。启动器直接校验文件并运行 uv，将解释器请求固定为 `cpython-3.12-windows-x86_64-none`，再检查解释器报告的平台。两个架构均使用 x64 uv、x64 CPython、x64 WebView2 加载器和同一批锁定的依赖。分析环境沿用桌面解释器。Python、依赖和 WebView2 均未打包。

构建时用固定版本的 uv 读取 Windows 运行时依赖树，将大文件的预计下载总量写入启动器。启动窗口根据已完成的下载和阶段估算进度，收到 WebView2 就绪信号后才显示 100%。首次同步在临时目录内复制项目配置和锁文件，仅将包文件地址改为清华 PyPI 镜像，并通过 `UV_PYTHON_INSTALL_MIRROR` 选择 npmmirror。临时副本保留原有版本与哈希，`UV_PROJECT_ENVIRONMENT` 指向应用目录的 `.venv`。镜像同步失败时使用原目录和官方源重试。显式离线自检不会进入联网分支。

### 安装目录和版本兼容

- 桌面程序与 UI 同为 0.2.7。构建前核对 `pyproject.toml`、`uv.lock`、`ui/package.json` 和 `ui/package-lock.json` 的项目版本。启动器在清单校验成功后显示桌面版本。
- 公开候选包解压到 `DataLab-0.2.7-cc0`，内部版解压到 `DataLab-0.2.7-all`。各版本使用独立的安装目录和桌面 `.venv`。使用同一个上级文件夹时，仍须确认同名目录不存在。
- `runtime/` 中的 `datalab-analysis` 单独管理版本。本轮沿用 0.1.0 的计算依赖和原锁文件，避免因桌面补丁改变项目记录的计算环境摘要。以后确实变更计算依赖时，须单独验证历史分析复算。
- 默认 uv 下载缓存可复用，应用安装和项目环境均复制依赖，避免就地修改缓存内容。不要删除仍有版本在用的托管 Python。用户偏好、示例副本、同一项目的 `.workbench` 及凭据可能被多个版本共用。更新或回退时先退出全部版本并备份项目、设置和示例，避免同时编辑同一项目。

默认双示例包输出在 `.local/releases/`，内部版默认输出在 `.local/internal-releases/`。历史归档可能留在旧目录，公开发布前始终按版本和 `--examples cc0` 校验选定的单份 ZIP，避免上传整个构建目录。文件名含程序版本和摘要前 12 个字符，旁边有同名 `.zip.sha256`。构建不会覆盖已存在的同名不同内容的文件。首次安装仍需网络获取 Python 和依赖，本包不提供全离线安装。

## 2. 构建检查范围

- 通过固定清单读取应用模块、两个 Python 环境的清单和锁文件、两个隔离进程模板。新增应用模块需要在审核后更新 `scripts/release.py` 的 `MODULES`。工作区里的项目、运行日志、凭据、示例生成缓存、开发虚拟环境和 `.env` 均不用于装包。
- 构建时自动复制仓库根目录中的 `LICENSE`，原样保留 MIT 声明并将它写入文件校验清单。缺少此文件时仍可做本机预览，脚本和包内说明均会警告。对外分发时必须核对包内 `LICENSE` 与仓库原文一致。
- 四个真实示例各自绑定完整 ZIP 的 SHA-256。允许的示例包含事先记录的公开数据、中间缓存、脚本和运行记录。严禁直接把 `.local/real-eval`、任意项目文件夹或个人数据目录复制进发行物。更新示例要重新核对每个文件、模型输入输出、个人信息、来源和使用条件后再修改摘要。
- 对打包组件进行基础的开发机路径、凭据模式检查。该检查只识别已定义的模式，仍需人工检查新进入清单的内容。
- 用锁文件和独立临时目录运行 `npm ci`、TypeScript 检查和 Vite 生产构建。构建目录不继承工作区的 `ui/dist`、`ui/public`、`.env` 和 `VITE_*` 注入。前端锁文件要求 npm 官方源和完整性摘要，生产依赖附带许可文件。
- uv 下载前固定 wheel 摘要，包内再验证 `uv.exe` 摘要。包内有 uv 许可文本与组件清单。两个 Python 环境用 uv 检查锁文件一致性，限定 PyPI 及带哈希的发行文件。安装时应用层仍需处理少量仅有源码的依赖，不能据此声称所有 Python 构建工具均已随包固定。
- 对外传输前使用独立可信渠道提供完整摘要。随包文件清单用于发现缺失、改写和损坏。对压缩包及摘要文件均有改写能力的人也可以同时替换它们，因而随包摘要不能作为签名或发行者身份认证。

## 3. 本地验收

将下面两个变量设为本次构建打印的 ZIP 和完整摘要。仅运行经过审核且确认为自己构建的包。

```powershell
$archive = '本次构建生成的 ZIP 完整路径'
$expected = '本次构建输出的 64 位 SHA-256'
& .venv/Scripts/python.exe scripts/release.py --verify $archive --sha256 $expected
& .venv/Scripts/python.exe scripts/check_release.py $archive --sha256 $expected
```

核对公开候选包时，在第一条命令末尾加上 `--examples cc0`，明确拒绝误选的内部版。第一条命令在不执行包内程序的情况下校验文件摘要、清单、重复文件、额外路径、版本、应用入口、工具及示例。第二条在新的临时目录执行真实启动器，调用 `--check` 安装项目环境并检查所选配置的全部真实示例。随后使用首次启动准备的 Python 与包内 uv 启动隔离脚本并核对计算值，在隐藏 WebView2 窗口点击一个示例，最后在**临时副本**中添加未收录的示例、改写一个程序文件，分别验证启动器会阻止打开。此过程会使用 Windows AppContainer、uv 缓存和本机 WebView2，不会使用个人项目或调用付费模型。环境依赖可能需要下载。

### 隔离测试首次安装

`scripts/check_first_start.py` 从指定版本的 ZIP 和可信 SHA-256 开始，使用独立的临时目录，重设子进程的用户、设置及临时目录，移除开发者的环境变量、模型配置及 Python 搜索路径。测试不使用真实用户的数据文件。请在受控开发机按顺序执行，首次完整自检会联网下载应用运行时和依赖，下载量及磁盘开销取决于版本。

```powershell
& .venv/Scripts/python.exe scripts/check_first_start.py $archive --sha256 $expected
```

1. 利用启动器的专用自检参数模拟没有可用 Python 的情况。启动器主动清理继承的 `UV_*` 变量，然后在临时用户目录内设置 `UV_PYTHON_INSTALL_DIR` 及 `UV_CACHE_DIR`。强制只使用 uv 管理的 Python，关闭托管解释器写入用户命令目录和注册表的选项。
2. 在没有已安装解释器与包缓存的情况下让 uv 强制离线，检查安装失败和重试提示。随后在同一目录开启联网安装并打开全部内置真实示例。自检使用 `sys.base_prefix` 与 `sys.executable` 核对实际解释器来源及虚拟环境路径。
3. 通过 uv 离线模式复查，移走这次测试产生的缓存后再次启动。最后恢复正常的解释器选择规则并在离线状态验证。正常启动会优先检测现有 Python 3.12 及默认 uv 缓存，缺少可用 Python 时才下载专用解释器。
4. 提供以下两个额外参数可在启动器测试中加入升级与回退。请使用不同构建的旧包与独立可信的旧版摘要。

```powershell
& .venv/Scripts/python.exe scripts/check_first_start.py $archive --sha256 $expected --previous $oldArchive --previous-sha256 $oldExpected
```

旧版本会解压到独立的目录，使用临时配置打开企鹅示例、修改收藏并重开。进程退出后，复制项目备份，用当前版本打开原项目，再用旧版本打开备份。检查原有分析 ID、答案和收藏状态。此项自检假定新旧应用所需依赖均可从同一临时缓存恢复。旧启动器没有离线测试开关时，在校验清单后直接用旧版附带的 uv 按旧锁文件安装。对于未包含草稿模块的本地历史预览包，校验器只识别已留存的整包摘要，当前打包器仍要求包含完整的模块列表。

测试仅限制子进程和 uv 的联网行为，未断开系统网络。测试不启用网卡管理、虚拟机、系统升级或其他 Windows 功能。此流程测试的是独立用户目录与空缓存，仍使用当前 Windows 内核和系统组件，不能代替全新 Windows 虚拟机或普通用户测试。

发布脚本的测试可在没有 Git 的公开源码目录中运行。只有校验四个真实示例的内部测试会因缺少附件而跳过。每次使用新的临时目录，避免多个测试进程争用同一位置。

```powershell
$tempTests = Join-Path $env:TEMP ("DataLab-tests-" + [guid]::NewGuid().ToString("N"))
& .venv/Scripts/python.exe -m pytest -q tests/test_release_bundle.py --basetemp $tempTests
```

## 4. 公开发布前需要另行核对的内容

1. 分别用全新 Windows x64 和 Windows 11 ARM64 普通用户环境复验安装、首次解释器下载、代理及断网失败提示、升级与回退。开发机临时目录测试不能覆盖所有机器策略。另需覆盖缺少 [WebView2 Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) 的场景。核对缺少时的联网补装、签名失败中止、已有运行时跳过安装、启动进度和重试。ARM64 设备还应预装原生 ARM64 Python，确认日志中仍为 x64 CPython，验证两个示例、受限计算及离线重开。
2. 检查正式版本标识、发布签名、下载渠道、升级方式和撤回预案。本流程未持有或调用签名凭据，也未向用户发送产物。
3. 核对示例的再分发授权与署名要求。[Palmer Penguins 项目](https://allisonhorst.github.io/palmerpenguins/)及 [nycflights13 项目](https://nycflights13.tidyverse.org/)列出 CC0。[Grunfeld 的 plm 资料](https://vincentarelbundock.github.io/Rdatasets/doc/plm/Grunfeld.html)与 [CWRU 轴承数据中心](https://engineering.case.edu/bearingdatacenter/welcome)可追溯数据来源，但本次未在这两页找到明确的商业转分发授权。需在取得适用授权、替换数据或调整公开分发内容后，再决定是否对外提供有关示例。
4. 核对前端打包依赖、字体、uv、Python 及二进制库的完整许可、版权告知和已知安全问题。随包文本与组件清单是核查起点，不能单独证明商业分发合规。
5. 首版免费。发布前仍应确认项目许可证、服务条款、模型费用说明、隐私告知、用户支持和故障反馈方式。技术试装的结果不能替代对开放源代码和第三方材料的审核。
