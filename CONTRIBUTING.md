# 参与 DataLab

DataLab 的应用源码采用 [MIT 许可证](LICENSE)。当前目标是让使用者直接在本机分析数据、看懂每一步并能随时回到另一条路径。无需启用模型即可开发和运行常规测试。

## 从源码开始

在 Windows x64 或 Windows 11 ARM64 上准备 uv、Node.js 和 npm。两个平台都使用 x64 CPython 3.12，ARM64 需要系统的 x64 仿真。使用本机可写的短目录，按 [开发与验证](docs/guide.md#开发与验证) 安装锁定依赖并构建界面。使用临时项目验证。源码与用户项目请放在不同目录。

- 界面在 ui/src，桌面调用经 lab/desktop.py 进入项目与任务逻辑。修改界面后必须重建 ui/dist。
- 数据读取和本机探索分别在 lab/dataio.py、lab/probe.py。模型请求及结构检查主要在 lab/agent.py、lab/contracts.py 和 lab/adaptive.py。
- 分析过程、历史树、复用和输出见 lab/project.py、lab/history.py、lab/paths.py、lab/runner.py。更改显示名或编号时请保留原始标识和来源关系。
- 新增文件时同时核对 [源码清单](scripts/source_release.py) 和 [Windows 发行清单](scripts/release.py)，避免预览包漏掉必要模块。

## 反馈与改动

报告问题时请写下版本、触发操作、实际结果和期望结果。优先提供能复现问题的最小合成样本。请勿提交密钥、项目目录、真实业务数据、包含本机用户名的路径、未脱敏日志或私密模型回复。发现可能涉及凭据或数据泄露的问题时，不要在公开讨论里粘贴复现所需的秘密。

建议先用失败用例复现，再连同修复提交测试。涉及模型的改动默认使用模拟服务。连接测试使用本地回环地址和临时凭据替身。真实服务测试必须由操作人主动启用，只用已获准发送的输入，并提前确认费用。

## 示例和分发

应用代码的 MIT 许可不替代第三方依赖、字体或数据的原许可。默认发布清单仅附带企鹅和纽约航班两份 CC0 示例，来源与复核方法见[真实模型实测](docs/real-model-evaluation.md)。缺少内部示例时会跳过相应的独立复核。请勿把本机完整工作目录直接公开。

参阅[源码包检查](docs/source-release.md)、[Windows ZIP 检查](docs/windows-release.md)、[安装器构建与验收](docs/windows-installer.md)及[首次试用记录](docs/preview-trial.md)。
