<h1 align="center">DataLab</h1>

<p align="center"><strong>看懂 AI 怎么分析数据，回到任意一步，换个思路继续。</strong></p>

<p align="center">
  <a href="https://github.com/glutamate-coder/DataLab/releases/download/v0.2.6/DataLab-0.2.6-Setup-Windows.exe"><strong>下载 Windows 安装版</strong></a>&emsp;
  <a href="https://github.com/glutamate-coder/DataLab/releases/download/v0.2.6/DataLab-0.2.6-preview-cc0-win-x64-arm64-a6b19dcc9250.zip">免安装 ZIP</a>&emsp;
  <a href="#快速上手">快速上手</a>&emsp;
  <a href="https://github.com/glutamate-coder/DataLab/releases/tag/v0.2.6">v0.2.6 预览版</a>&emsp;
  <a href="https://github.com/glutamate-coder/DataLab/releases/download/v0.2.6/DataLab-0.2.6-source.zip">源码包</a>&emsp;
  <a href="LICENSE">MIT</a>
</p>

**0.2.6 更新**　右侧对话支持取消并恢复原文，运行框直接显示装库进度。在「设置 → 关于」可以查看当前版本，联网后自动检查更新。

**DataLab 是一款用于探索性数据分析的开源 Windows 桌面应用。** 打开本地文件夹，勾选数据，用自己的话提问。AI 会给出一份可以逐步检查和修改的分析方案。你确认后，AI 编写 Python 脚本，DataLab 在本机运行，并把图表、数据和解释放回对应的步骤。

你可以用 Excel、CSV、JSON 或 Parquet 文件分析业务记录，读取 SPSS 或 Stata 格式的问卷数据，也可以从 MATLAB 或 HDF5 文件中选取实验信号。[查看支持的数据格式和使用限制](docs/guide.md#项目与复现)

## 为什么要保留分析过程

打开随附的 [2013 年纽约航班数据](examples/README.md)，问 AI「航班平均晚到多久？」看到 6.9 分钟这个答案，你可能会追问，**提前到达的航班也算进去了吗？**

| 计算方式 | 纳入的航班 | 平均晚到 |
| --- | --- | ---: |
| 提前到达记为负数，准点记为零 | 有到达延误记录的 327,346 班 | **6.9 分钟** |
| 只计算晚到的航班 | 其中到达延误大于零的 133,004 班 | **40.3 分钟** |

探索数据时，一个结果常常引出下一个问题。你改了筛选条件，又让 AI 按航司分组、改用中位数。十几轮对话后，光看最后一张图，很难说清**这次到底算了哪些航班**。想回到只改了筛选条件的那一版，又得翻遍聊天记录。

在 DataLab 里，左侧的**历史树**保留了不同的尝试。点选其中一步，中间的**分析流程**就会显示从原始数据到这一步的处理过程。你可以追问 AI、修改步骤，或从这里继续分析。

## 可分支的历史树

在下面的实验里，48 个人分别在有提示和无提示的情况下答题。我们想知道提示能否让人反应更快。**如果只换最后的检验方法，结论还成立吗？**

右键点击历史树里的汇总步骤，选择「从此分支新建分析」。沿用前两步的数据，把配对 t 检验换成 Wilcoxon 符号秩检验。原来的结果还在，勾选两条分支就能并排比较。

![从取均值这一步新建分支，沿用前两步的数据，并排比较配对 t 检验和 Wilcoxon 检验](docs/demo/history-tree.gif)

## 看得懂、可编辑的分析流程

**几次特别慢的反应，会不会拉高均值？** 展开第 2 步，看看 AI 为什么要按人汇总。点「预览数据变化」，就能对照汇总前后的表格。

你可以让 AI 把方案改成「每人取中位数」，也可以像动图里这样，点「修改这一步」，直接编辑计算规则。保存草稿，确认后再运行。

![展开分析步骤，预览汇总前后的数据，把计算规则从均值改为中位数并保存草稿](docs/demo/editable-workflow.gif)

两段动图使用模拟实验数据和预设模型回复，计算在本机完成。

## 快速上手

**先看示例，无需 API 密钥。** [安装或解压](docs/windows-quickstart.md)后启动 DataLab，等环境就绪。在首页打开「纽约航班延误」，点「查看结果」找到 6.9 分钟，再回到「计算平均延误」核对筛选条件。

**再试一次分支分析。** 40.3 分钟是用同一份数据另算的结果。[接入模型](docs/guide.md#启用模型)后，右键点击「匹配航司」，选择「从此分支新建分析」，输入下面这句话。

> 只保留到达延误 `arr_delay` 大于 0 的航班。告诉我有多少班，平均晚到多少分钟。

点「生成新方案」，核对筛选条件后点「采纳并运行」，再和上表对照。

**用自己的数据做分析**

1. **打开项目。** 在首页选择文件夹，勾选要分析的文件。在「项目背景」写下数据怎么来的、每行代表什么。
2. **提出问题。** 在「设置 → 模型与数据」启用自己的 OpenAI 兼容接口。回到「项目概览」输入问题，点「生成方案」。还没想好问什么，可以点「帮我探索数据」，先看初步发现和建议。
3. **核对并运行。** 逐步检查 AI 的方案，可以让 AI 修改，也可以手动编辑。点「采纳并运行」查看结果。想换个条件再试，就从相应步骤新建分支。

---

Windows x64 和 Windows 11 ARM64 共用同一个安装包。ARM64 通过系统的 x64 仿真运行，尚未在 ARM64 设备上实测。不支持 32 位 Windows。首次启动联网准备 Python 和依赖，缺少 WebView2 时自动补装。预览版未签名，请用同一版本的 SHA-256 清单核对下载文件。上方下载链接对应 [0.2.6 校验清单](https://github.com/glutamate-coder/DataLab/releases/download/v0.2.6/SHA256SUMS.txt)。使用远程模型时，问题、字段和统计摘要等会发送给服务商，可能产生费用。

[安装与启动](docs/windows-quickstart.md)　　[使用指南](docs/guide.md)　　[两个入门示例](examples/README.md)　　[隐私与模型费用](docs/privacy.md)　　[参与开发](CONTRIBUTING.md)
