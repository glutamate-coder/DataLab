<h1 align="center">DataLab · AI 数据科学工作台</h1>

<p align="center"><strong>回到任意一步，换个方法试试。原来的结果还在。</strong></p>

<p align="center">
  <a href="https://github.com/glutamate-coder/DataLab/releases/download/v0.2.1/DataLab-0.2.1-Setup-win-x64.exe"><strong>下载 Windows 安装版</strong></a>　·　<a href="https://github.com/glutamate-coder/DataLab/releases/download/v0.2.1/DataLab-0.2.1-preview-cc0-win-x64-e43d8ef770d6.zip">免安装 ZIP</a>　·　<a href="https://github.com/glutamate-coder/DataLab/releases/tag/v0.2.1">v0.2.1 预览版</a>　·　<a href="LICENSE">MIT</a>
</p>

## 历史树 · 从任意一步创建分支

**换一种检验，结论还成立吗？** 右键点击历史树里的汇总步骤，选择「从此分支新建分析」。沿用 48 人的反应时间数据，把配对 t 检验换成 Wilcoxon 检验。勾选两条分支，就能并排比较结果。

![从取均值这一步新建分支，沿用前两步的数据，并排比较配对 t 检验和 Wilcoxon 检验](docs/demo/history-tree.gif)

## 分析流程 · 看懂每一步，也能改每一步

**几次特别慢的反应，会不会拉高均值？** 展开第 2 步，看看为什么这样算，再预览汇总前后的数据。点「修改这一步」，把「每人取均值」改为「每人取中位数」。保存草稿，确认后再运行。

![展开分析步骤，预览汇总前后的数据，把计算规则从均值改为中位数并保存草稿](docs/demo/editable-workflow.gif)

两段演示使用本机生成的练习数据和预设模型回复，计算在本机完成。

---

**第一次用？** 环境就绪后，打开[企鹅体重或纽约航班示例](examples/README.md)，无需 API 密钥就能查看完整流程和结果。

Windows 11 x64 · 需要 WebView2 · 首次启动需联网 · 预览版未签名，请核对 [SHA-256](https://github.com/glutamate-coder/DataLab/releases/download/v0.2.1/SHA256SUMS.txt)

[安装与启动](docs/windows-quickstart.md) · [使用指南](docs/guide.md) · [隐私与模型费用](docs/privacy.md) · [参与开发](CONTRIBUTING.md)
