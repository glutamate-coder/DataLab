# 模型、项目文件与费用

DataLab 可以只在本机使用。默认关闭模型，不需要注册 DataLab 账号。首次安装、准备项目环境或添加软件包时，启动器和依赖管理器可能访问软件源下载 Python 与依赖。缺少 WebView2 时，Windows 发行版会访问微软服务获取并安装运行时。浏览随附示例不会重新请求分析。

桌面和项目环境的 Python 依赖优先从清华大学 PyPI 镜像获取，专用 Python 优先从 npmmirror 获取。镜像同步失败时会重试官方软件源。下载服务可以看到请求方的 IP 地址、所需软件包名称、版本和平台信息。准备环境不需要上传用户项目或模型密钥。

图形启动器在 %LOCALAPPDATA%\DataLab\logs\startup.log 保存最近一次启动的系统架构、组件版本、下载源、依赖准备输出和错误信息。日志保存在本机，不会自动上传。分享日志前请检查并遮住个人路径、网络地址等信息。

从 0.2.7 起，进入工作台前需确认[使用须知与风险提示](windows-quickstart.md#使用须知与风险提示)。本机设置文件 `settings.json` 中的 `notice_revision` 记录已确认的声明版本，不上传该记录。关闭确认页不会记录同意。启动器可能已联网准备运行环境，工作台的更新检查在确认后才开始。

新手指导在本机记录是否已看过，跳过或使用后可从首页重新打开。手动保存的项目知识可供本项目的各个分析分支使用，启用模型后可能随请求发送。模型参考文档的共享开关单独控制参考文件。修改或删除项目知识会保留已有方案与报告中当时使用的内容。

桌面版联网启动时会向 GitHub 查询 DataLab 的公开发布记录。应用保持打开时每六小时自动检查一次，恢复联网时也会检查并优先复用有效缓存。你可以在「设置 → 关于」手动检查。GitHub 可以看到请求方的 IP 地址，检查请求不含本机版本号、项目内容或模型密钥。应用不会自动下载安装。启动前设置环境变量 `DATALAB_DISABLE_UPDATE_CHECK=1` 可关闭检查。

## 第一次连接

在「设置 → 模型与数据」填入你信任的 OpenAI 兼容服务地址和模型名称。远程服务使用 HTTPS，本机服务可用本地回环地址。核对地址后在密钥框输入密钥，无需密钥的本机服务可留空。不要把密钥放进地址、模型名、问题或项目文件。

| 操作 | 可能离开本机的内容 |
| --- | --- |
| 检查接口、读取上下文窗口 | 访问模型信息接口。请求包含模型名和该地址适用的鉴权信息。检查按钮不会保存设置，读取成功也不能保证对话可用 |
| 单独测试对话 | 向已保存的接口发一条简短测试消息，可能计费 |
| 整理项目背景 | 草稿、已确认的项目知识、字段与摘要。开启资料共享后附上资料文件名和相关片段，模型可按文件、页码或关键词再查最多 3 次。内嵌图片需另行授权 |
| 帮我探索数据 | 问题、背景、字段、结构、摘要和本机计算结果。仅在开启文字共享且模型主动请求时附加匹配的资料摘录。此入口不附加输入行或参考图片 |
| 查阅字段与参考资料 | 模型可根据摘要查找所选表的字段名，也可在授权范围内请求项目资料库中的匹配片段。每项探索、方案设计或追问合计最多追加 3 次这类查阅 |
| 数据页预览 | 在本机读取表格、数组、文本、图片或音视频，不触发模型请求 |
| 预览模型输入 | 在本机查看拟发送内容。仅打开预览不会向模型提交项目数据 |
| 新问题的第一次方案请求 | 默认使用字段和统计摘要。在本机预览后主动选择单次附带样例，每张表最多发送前 8 行。8 行及以下的小表可能全部发送 |
| 后续探索、修改、代码、解读和追问 | 按任务使用问题、已确认条件、相关历史、字段与统计摘要、代码和计算结果。参考文字、图片另行授权，不附加输入行 |
| 只改绘图 | 修改要求、图名、系列名、类型、字段结构及排版信息（如子图范围、边距、误差棒是否可见、图注长度与画布位置）。重绘接口不附带数据数组、图注原文或标在数据点上的坐标值。绘图时在本机读取已有图形的数据 |
| 图表排版优化 | 先在本机检查并调整。新生成或重绘的图仍有冲突时，启用模型的情况下，每个版本至多自动请求一次，可能计费。只传画布尺寸、元素类型、索引、重叠像素数和布局信息，不传整图、原始数值数组或标签正文。重新打开项目时只做本地检查，历史图可手动请求。 |
| 自动修复 | 必要的代码、摘要、错误类别及可确定的位置。修复或重试可能产生额外模型调用 |

模型服务的计费和数据保留规则由服务商决定。一次分析可能需要多次请求。取消操作不能撤回之前已发出的请求。服务拒绝大请求后再改发摘要，也无法收回第一次提交。

## 本机探索会发送什么

规划、探索、追问、代码生成与修复、图表修改等请求会附带项目运行环境的 Python 版本、已安装的第三方包名和版本号，包括间接依赖。环境尚未准备好时会注明基础依赖要求。清单不包含本机安装路径、软件包描述或其他项目的依赖。可在「项目环境」查看已安装版本，在「预览模型输入」中查看方案请求的环境信息。

- **本机初查。** 工作台先快速检查结构，对部分字段做基础初查。「帮我探索数据」启用模型后，编写探索脚本和推荐问题通常至少需要两次模型请求。
- **主动查阅。** 「帮我探索数据」「生成方案」和追问都可以依据结构与摘要查找所选表的字段名，或查阅已授权的项目资料。每项任务最多追加 3 次查阅，字段和资料共用这 3 次机会。工作台在项目资料库中检索，排除本次选中的输入及内容完全相同的副本。经过转换、改写的资料仍可能匹配。
- **资料权限。** 「帮我探索数据」只有在你开启文字共享、模型也主动请求时才会发送匹配的文字摘录，始终不发送参考图片。方案设计与追问使用原有的文字和图片授权。开启资料共享不会允许模型通过脚本自由读取任意文件或执行系统命令。
- **按需计算。** 模型可编写脚本在本机隔离环境中计算更复杂的汇总。每个任务最多完成 4 轮临时实算，另有一次脚本修正机会。每轮会把核对后的数值指标、来源和字段交给模型，不会重复提交样例行。小分组的统计量也可能透露个人信息。查阅次数和计算轮数分开计算，两者都可能增加模型请求与费用。
- 完整的临时探索记录保存在当前应用会话内，可能因缓存上限被移除。生成的方案、已保存的对话及采用推荐时引用的依据仍会随项目保存。点「保存为分支」会在项目中写入脚本、指标、报告和来源，保存本身不请求模型。保留的分支在后续请求中使用表格摘要。
- 长方案按批请求脚本，遇到输出或上下文限制会自动缩小批次。后续请求可能带有上一批的脚本和接下来要做的操作。批次、额外核对、历史查阅和失败重试都可能单独计费。所有脚本核对完成后才会开始本次正式计算。

### Local exploration, sharing and costs

**Explore my data** starts with quick local checks of the structure and a subset of fields. With AI enabled, it usually makes at least two requests for code and recommendations. During exploration, planning and follow-up questions, the model can use summaries to look up fields in selected tables and consult authorized project references. Each task allows up to 3 additional lookups in total across both sources.

For more complex summaries the model can write scripts that run locally in isolation. Each task allows up to four successful calculation rounds and one correction attempt, counted separately from lookups. The model receives computed metrics, sources and fields. Lookups, calculations, code batches and retries may each incur additional provider charges.

**Table data defaults to field names and statistical summaries for every model request.** For a new question, open **Preview model input** to review the content locally. Only if you explicitly opt in there can the first planning request include up to the first 8 rows of each selected table. **A table with 8 rows or fewer may be sent in full.** This choice applies once. Subsequent exploration rounds, clarifications, edits, branches, code generation and repair, interpretation, chat and retries use summaries again. Sending a smaller request cannot retract data already submitted.

**Explore my data** sends matching text excerpts only when you enable reference text sharing and the model requests them. It excludes individual input rows and reference images. Planning and chat retain their separate permissions for reference text and embedded images, both off by default. DataLab searches the project library and excludes selected inputs and identical copies. Reformatted or paraphrased copies may still match. Exploration scripts cannot read arbitrary files or run system commands.

Field names, file names, messages, reference excerpts, history, code and statistics can still disclose sensitive information. Long plans use smaller code batches if a length limit is reached.

Temporary calculations are held in a limited session cache. Plans, conversations and evidence used in recommendations can remain in the project. Choose **Save branch** before closing to keep a replayable record locally. Saving makes no model request. The resulting branch excludes individual input rows from subsequent model requests. Switching the interface language preserves existing content and sharing settings.

## 控制共享

- 所有模型调用默认仅使用表格字段与统计摘要。即使没有样例行，字段名、文件名、分组名、极值、项目背景、计算结果和代码也可能透露信息。摘要模式不提供匿名化保证。
- 仅在新问题的「预览模型输入」中可主动选择单次附带样例行。请先在本机逐表核对，特别留意姓名、账号、备注等列。**每张表最多附带前 8 行，8 行及以下的小表可能整表发送。** 附带范围仍受上下文预算约束。
- 选择只对该新问题首次设计方案的第一条请求有效。后续探查、澄清、方案修改、分支、生成或修复代码、解读、追问和重试都用摘要。直接点「生成方案」也只用摘要。
- 参考文字和内嵌图片有各自的共享开关，默认均关闭。选择附带样例行不会打开这两个开关。即使只使用摘要，另行授权的参考资料仍可能发出。
- 例如 MATLAB 的 MAT 文件会提供变量名称、形状和类型等结构说明，原始文件和采样序列不会作为输入记录发送。脚本可以在本机读取所选文件内的其他变量。请先移除与本次任务无关的敏感内容。
- 更改地址会清空密钥输入框，并重置界面的参考资料选项。保存前请核对该地址，留空可能沿用该地址已有凭据。已有进行中的请求仍可能按启动时的设置完成。处理限制较多的资料时，请先停下之前的任务，再检查配置。

## 本机保存和清理

- 界面保存的密钥按服务地址写入 Windows 凭据管理器。移除时在原地址勾选移除系统凭据并保存。若该地址另有开发用的明文 .env，程序仍可能读取其中的密钥。应用设置、最近项目路径和示例副本位于 %LOCALAPPDATA%\DataLab 下。
- 项目目录和 .workbench 保存历史、输出、脚本、运行日志及中间数据。未提交草稿由当前 Windows 用户加密，依赖原项目路径，可从底栏管理或关闭。原始数据、脚本、历史及结果没有这项加密。
- 不要直接分享项目文件夹、截图或完整日志。删除历史前可预览影响范围。彻底删除项目回收站中的生成记录，不会删除你原来的文件、单独保存的导出、外部备份或模型服务商的副本。
- 如果意外粘贴或发送密钥，请在对应服务商处停用并轮换密钥。清空本机输入框无法撤销服务商发出的密钥。
