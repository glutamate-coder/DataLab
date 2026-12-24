# 审查和复现 DataLab 源码包

源码包面向希望阅读代码、修改界面、运行测试或自行构建的用户。想直接运行桌面应用，请使用 [Windows 安装版或 ZIP 版](windows-quickstart.md)。源码包附带两个公开示例和[安装器构建脚本](windows-installer.md)，不包含 Windows 可执行程序、Python 解释器、已安装依赖或构建好的界面。

## 核验收到的源码

先从可信发布渠道取得 ZIP 文件与对应的 SHA-256。请在解压或运行代码之前使用 PowerShell 校验整个文件，比较全部 64 位十六进制字符。文件名中的版本号请按实际下载版本填写。

```powershell
$zip = '.\DataLab-0.2.7-source.zip'
$expected = Read-Host '输入可信渠道公布的 SHA-256'
$actual = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
if ($expected -notmatch '^[0-9A-Fa-f]{64}$' -or $actual -ne $expected) {
    throw '摘要不一致，停止解压'
}
$dest = Join-Path (Get-Location) ('source-' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $zip -DestinationPath $dest
```

如有独立取得并信任的同版源码，可在该源码目录用 Python 3.12 再检查文件清单与 ZIP 结构。命令中的 `$zip` 需要指向待核验的 ZIP。

```powershell
python .\scripts\source_release.py verify $zip --sha256 $expected
```

同目录的 `.zip.sha256` 方便传输后比对。若 ZIP 和摘要都来自同一份未知来源，两者一致也无法证明发布者身份。内部 `SOURCE-MANIFEST.json` 列出每个输入文件的相对路径与 SHA-256，清单自身由整个 ZIP 的摘要覆盖。

## 从源码生成本地审阅包

在可信源码根目录打开 PowerShell，确认 `python --version` 为 Python 3.12。以下步骤只用标准库，不启动应用、不读取模型配置、不下载依赖，也不会上传文件。

```powershell
python .\scripts\source_release.py check
if ($LASTEXITCODE) { throw '源码自检未通过' }
$out = Join-Path '.local' ('source-' + [guid]::NewGuid().ToString('N'))
python .\scripts\source_release.py build --out $out
if ($LASTEXITCODE) { throw '构建未完成' }
Get-ChildItem -LiteralPath $out
```

`check` 只在内存中检查输入和重建结果。`build` 从 `pyproject.toml` 读取版本并核对应用与计算环境的依赖锁、前端版本、项目许可及示例摘要。省略 `--out` 时输出到 `.local\source-releases`，已有同名 ZIP 或摘要时停止。脚本生成 `DataLab-版本-source.zip` 和 `DataLab-版本-source.zip.sha256`。

将源码包解压到另一个空目录，进入包含 `pyproject.toml` 的子目录，用相同命令再次构建。相同源码应生成字节一致的 ZIP。打包时按路径排序、固定时间和权限、统一换行并直接存储文件。批处理使用 CRLF，其余文本使用 LF。构建不依赖 Git 记录、文件时间或本机目录名称。

## 发布前的人工审查

- 按 `scripts/source_release.py` 中的明确文件清单逐项核对变化。新增模块应先审查内容，再更新清单。检查 [MIT 许可](../LICENSE)、[隐私说明](privacy.md)和[参与开发指南](../CONTRIBUTING.md)。
- 仅附带两份固定摘要的实测示例，数据源为 [Palmer Penguins](https://allisonhorst.github.io/palmerpenguins/) 和 [nycflights13](https://nycflights13.tidyverse.org/)，均标注 CC0。示例 ZIP 自带对应公开数据、离线回看所需的分析记录、脚本和中间结果。替换任何一个示例都需要重新审核内容、来源及摘要。
- README 仅附带 `docs/demo/` 下两段经审核并固定摘要的操作动图。更新时请逐帧检查可见数据与路径，确认可以公开后再更新 `DEMOS` 清单。
- 不自动收集其他媒体、用户项目、Git 元数据、环境文件、凭据、运行环境、缓存、开发记录或本地构建目录。文字扫描可发现常见凭据和用户目录痕迹，不能保证识别所有私人信息。请另行检查源文件、测试夹具、文档与示例中的实际内容。
- 在独立目录按[开发与验证](guide.md#开发与验证)安装依赖并构建前端。桌面应用与计算环境各有一份锁文件。运行涉及本机脚本的测试前，请同时执行根目录的 `uv sync --locked --python cpython-3.12-windows-x86_64-none` 和 `uv sync --directory runtime --locked --python cpython-3.12-windows-x86_64-none --link-mode copy`。如果只准备了前者，探索测试会提示“项目环境尚未准备好”。
- 真实模型测试需要用户自行配置服务，可能产生费用。源码审查和打包都不会执行这些测试。
- 如需制作可直接启动的 Windows 版本，另见 [Windows 打包核验步骤](windows-release.md)。
