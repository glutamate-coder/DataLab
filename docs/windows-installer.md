# DataLab 的 Windows 安装版

安装版和同版本的公开 ZIP 使用相同的应用文件，均附带企鹅体重比较、纽约航班延误两份示例。应用采用 MIT 许可证，示例数据按 CC0 提供。详见安装目录中的 `LICENSE`、`examples/README.md` 和 `notices`。

## 安装与卸载

1. 同一个安装器适用于 Windows x64 和 Windows 11 ARM64（x64 仿真，待实机验收）。不支持 32 位 Windows 和 Windows 10 ARM64。下载后用 `Get-FileHash -Algorithm SHA256` 核对安装包与可信发布渠道的完整摘要。此版本未签名。若系统或单位策略拦截，请先核对来源并遵循设备管理要求。
2. 双击 `DataLab-0.2.7-Setup-Windows.exe`。向导仅为当前用户安装，无需管理员权限。可保留默认路径 `%LOCALAPPDATA%\Programs\DataLab\0.2.7`，也可输入路径或点击「浏览」选择本机可写的新目录或空目录，例如 `D:\Apps\DataLab\0.2.7`。请确认最终路径，不要选择项目文件夹。
3. 默认勾选「创建桌面快捷方式」。如果只想从开始菜单启动，请取消勾选。安装结束后应用不会自动启动。
4. 从桌面或开始菜单打开 **DataLab 0.2.7**。首次启动需联网准备 Python 3.12 和应用依赖，启动窗口会显示当前步骤，失败后可查看日志并重试。仅在缺少 WebView2 时联网获取微软签名的安装引导程序。环境就绪后，无需模型密钥即可浏览示例。详见[首次使用说明](windows-quickstart.md)。
5. 卸载前请关闭所有 DataLab 窗口。通过 Windows「设置 → 应用 → 已安装的应用」选择对应版本卸载，也可运行程序目录中的 `Uninstall.exe`。卸载程序根据安装时记录的路径移除安装清单中的程序文件、对应的快捷方式和卸载项。

从 0.2.5 开始，首次启动创建桌面环境时，启动器会在安装目录的 `.venv` 内记录文件清单。卸载器核对安装路径、环境目录标识和清单，清理内容仍与记录一致的环境文件，再移除空目录。正常卸载后可在原路径重新安装。

已有或被替换的环境、失效清单对应的环境、用户新增或修改的文件及链接会保留。清理过程跳过符号链接和目录联接。若有剩余文件，请核对并移走需要保留的内容，或选择新的空目录安装。卸载不会清理其他版本残留、项目及其计算环境、示例副本、用户设置、Windows 凭据、共享 Python 或下载缓存。不同版本共用用户设置和示例副本，升级前请备份并关闭其他版本。

## 静默安装

在命令提示符中使用 `/S` 静默安装。加上 `/NoDesktop` 可取消桌面快捷方式。`/D=` 后接完整安装路径，必须放在命令末尾，即使路径包含空格也不要加引号。

```bat
DataLab-0.2.7-Setup-Windows.exe /S /NoDesktop /D=D:\My Apps\DataLab\0.2.7
```

## 从公开源码构建

在 Windows x64 上按[构建说明](windows-release.md)准备应用开发环境和双示例 ZIP。使用 `.venv` 中的 Python 3.12、Pillow 和 pywin32。输入必须是自己审核过的本地构建，构建过程中会执行安装程序和包内启动器的文件校验。

```powershell
$archive = '本次构建的公开 ZIP 路径'
$expected = '由 ZIP 构建命令打印的完整 SHA-256'
& .venv/Scripts/python.exe scripts/installer.py $archive --sha256 $expected
```

追加 `--check-environment` 可以在临时安装目录实际准备两次桌面环境，再检查卸载后目录是否移除并验证原路径重装。这一步可能联网下载 Python 或依赖。`--offline` 仅要求使用本机缓存的 NSIS 编译器。

脚本先核对 ZIP 的摘要、发布清单、两份示例和 MIT 许可证。首次构建会获取 [NSIS 3.13 便携编译器](https://sourceforge.net/projects/nsis/files/NSIS%203/3.13/)，校验固定的 SHA-256 后缓存于 `.local/release-cache`。编译器只在临时目录解压，无需安装。缓存已就绪时可追加 `--offline`。安装向导采用 NSIS 的 Modern UI、zlib 压缩和 Unicode 文本，详见 [NSIS 许可说明](https://nsis.sourceforge.io/Docs/AppendixI.html)。

构建过程会在隔离的临时路径中运行所生成的 EXE，逐一比对安装文件，验证自定义目录、桌面快捷方式的两种选择、开始菜单、启动器、卸载、空目录重装、用户文件保留及非空目录保护。测试模式将开始菜单和桌面重定向到临时目录，并跳过 Windows 卸载注册表写入。它不自动启动应用。正式分发前仍应分别在干净的 Windows x64 和 Windows 11 ARM64 普通用户环境中核对交互式向导、真实桌面、开始菜单和卸载列表，以及首次联网准备依赖的流程。

校验通过后，脚本在 ZIP 旁生成安装器和同名 `.exe.sha256`，也可指定 `--output` 目录。不会覆盖同名但内容不同的文件。请以实际构建输出的摘要为准。
