# DataLab 0.2.7 Windows 版快速入门

DataLab 桌面版免费开源，应用代码采用 MIT 许可证，详见安装目录中的 LICENSE。示例数据、字体和第三方工具各自适用其许可。使用自己的模型服务时，提供商可能按其服务条款收费，应用不附送模型额度。

- 适用于 Windows x64 和 Windows 11 ARM64。两者使用同一安装包。ARM64 通过 Windows 的 x64 仿真运行，暂未在 ARM64 实机验收。不支持 32 位 Windows 或 Windows 10 ARM64。本次发行未签名。安装或解压前，请核对下载来源和完整的 SHA-256。Windows PowerShell 命令为 Get-FileHash -Algorithm SHA256 -LiteralPath '下载的文件完整路径'。随包清单用于检查文件缺失和损坏，不能替代可信来源或数字签名。
- 安装版用户请运行 DataLab-0.2.7-Setup-Windows.exe。向导会为当前用户安装。保留默认路径或选择一个自己有写入权限的新目录或空目录，例如 D:\Apps\DataLab\0.2.7。默认勾选「创建桌面快捷方式」，可取消。安装后可从桌面或开始菜单打开 DataLab 0.2.7。卸载时先关闭工作台，再到 Windows「设置 → 应用 → 已安装的应用」中找到 DataLab。
- ZIP 版用户请在本地可写目录完整解压，使用简短路径，例如 D:\DataLab。打开解压后的 DataLab-0.2.7-cc0 文件夹。不要在压缩包内直接运行，不要覆盖旧版本或开发目录。
- 首次启动需联网。包内包含预构建的界面和 uv，无需自行安装 Node.js 或 npm。启动器会检测 Microsoft Edge WebView2，仅在缺少时从微软官网下载并验证安装程序，安装后再次检查版本。Python 和依赖不随包分发。启动器只选择 x64 CPython 3.12，即使本机已有 ARM64 或 32 位 Python。支持复用本机默认的 uv 依赖缓存。如没有兼容的解释器，会将专用 Python 安装到 %LOCALAPPDATA%\DataLab\python。首次下载依赖、首次使用每个项目的本地计算环境均需要时间和磁盘空间。

- 启动分为五步，依次检查系统、校验文件、准备 Python、安装依赖、打开工作台。进度条按阶段和已完成的大文件下载量估算，等工作台就绪才会到 100%。预计剩余时间会随下载速度和本地缓存调整。下载单个大文件时，百分比可能暂时不变。
- 首次准备桌面环境时，依赖包优先从清华大学 PyPI 镜像下载，专用 Python 优先从 npmmirror 下载。镜像同步失败后自动切换到官方源重试。启动器保留原锁文件和包校验值，不修改全局下载配置。已有环境优先离线检查，WebView2 仍由微软提供。
- 项目计算环境单独准备。确认安装额外软件包后，运行框会显示库名、安装进度和预计剩余时间。点击「项目环境」可查看详细进度。项目依赖同样优先使用清华大学 PyPI 镜像，失败后自动切换至官方源。

## 使用须知与风险提示

DataLab 是一款开源的 AI 驱动的探索性数据分析工具，目前处于预览阶段。

- **本机运行**　本软件可能在您的计算机上执行 AI 生成的 Python 脚本。尽管软件已采取相应的安全防护措施，仍无法完全排除程序错误、运行异常、数据丢失或其他风险。
- **备份数据**　使用前，请备份重要数据，建议使用原始数据的副本进行分析。
- **核实结果**　AI 生成的代码、图表及分析结论可能存在错误，请您自行核实。
- **第三方服务**　启用第三方模型服务后，部分分析相关信息可能会发送至您所配置的服务商，请谨慎处理敏感及保密数据。

> **免责声明**　本软件按现状提供，在适用法律允许的范围内，开发者不对因使用本软件而产生的损失承担责任。法律规定不得免除的责任除外。

从 0.2.7 起，首次进入工作台前，请阅读上述提示，勾选「我已阅读并理解上述风险提示。」并点击「同意并继续」。如不同意，请点击「退出软件」。从旧版升级的用户也需确认一次。确认记录保存在当前 Windows 用户的本机设置中，同一版声明无需重复确认。

## 开始使用

1. 从桌面或开始菜单启动，或在 ZIP 版目录双击 DataLab.exe。启动窗口会显示环境准备进度，初次下载及加载可能需要几分钟。环境就绪后，先确认「使用须知与风险提示」，再进入首页。首页的「新手指导」可以跳过，也可以随时重新打开。
2. 先看「企鹅体重比较」。点「查看结果」，比较三种企鹅的平均体重，再看看 344 条记录中为什么只有 342 条参与计算。
3. 再看「纽约航班延误」。展开「匹配航司」和「计算平均延误」，对照航司的有效航班数与平均到达延误。示例操作和数据来源见 examples/README.md。
4. 查看历史、数据、代码和实测记录无需模型密钥，也不会重新运行脚本。准备好自己的数据后，请在安装目录外创建独立的项目文件夹。需要统一记录单位、定义和分析规则时，在「项目背景 → 项目知识」逐条添加。分析中回答的澄清问题只影响相应分支。

在「设置 → 关于」可以查看当前版本。联网时 DataLab 会自动检查 GitHub 发布页。发现新版后，设置图标旁会出现小圆点。点「查看新版本」可打开发布页，自行决定是否下载。

## 第一次连接模型

默认关闭模型，无需注册 DataLab 账号。只浏览内置示例可跳过以下步骤。

1. 打开「设置 → 模型与数据」，填入可信的 OpenAI 兼容服务地址和模型名称。远程服务用 HTTPS，本机服务可用回环地址。核对地址后在密钥框输入 API 密钥。无需密钥的本机服务可留空。已有凭据的地址留空时可能沿用原密钥。
2. 点击「检查接口」。这里只通过 GET 请求读取模型信息，会向该地址发送模型名和适用的鉴权信息。检查不会发送项目数据、发起对话或保存设置。读取成功也不能保证对话可用。
3. 核对参考资料文字和图片权限，启用模型并保存。启用后可自动读取上下文容量。要验证实际对话，请在设置中另行点击「向已保存的服务发送一条测试对话（可能计费）」。该操作会向已保存的服务发送一条简短消息。

如果旧版在输入或更换密钥时提示「配置未保存」，请在 0.2.7 中核对服务地址，重新输入密钥并点击「保存设置」。再次打开设置，密钥框显示「已配置，留空沿用」即可。密钥保存在 Windows 凭据管理器中，输入框不会显示已保存的密钥。

在右侧对话框发送消息后，你会立即看到自己发出的内容。等待回复时不能再发消息。点「取消」可以把原文放回输入框，修改后再发。取消后工作台会忽略迟到的回复。已发送给模型服务的请求可能仍会计费。

## 共享数据前

- 所有模型请求默认只使用表格字段与统计摘要。文件名、分组、极值、问题、背景、相关历史、代码和分析结果也可能包含敏感信息。摘要模式不保证匿名。参考文字与内嵌图片分别授权，默认关闭。
- 输入新问题后，可点「预览模型输入」在本机核对内容。主动选择附带样例后，仅首次方案设计请求可附带样例，每张表最多发送前 8 行。**8 行及以下的小表可能整表发送。** 后续探索、修改方案、编写或修复脚本、解读、追问及重试都使用摘要。
- **English** · All model requests use field names and summaries for table data by default. For a new question, **Preview model input** lets you review the data locally and explicitly include up to the first 8 rows of each selected table in the first planning request only. A table with 8 rows or fewer may be sent in full. Later exploration, edits, coding, chat and retries use summaries. Reference text and images have separate permissions, both off by default.
- 探索、方案设计和追问都能按需查找所选表的字段和已授权的项目资料，每项任务合计最多追加 3 次查阅。资料检索排除所选输入和内容相同的副本。「帮我探索数据」只在开启文字共享且模型主动请求时发送匹配的文字摘录，不附加参考图片或逐行输入。方案设计和追问仍按单独的图片授权处理。
- 本机先做快速结构检查和局部初查。模型可编写隔离脚本计算更复杂的汇总，不能通过脚本自由读取任意文件或执行系统命令。MAT 文件可提供变量名、形状与类型，本地脚本仍可读取所选文件的其他变量。
- **English** · Exploration, planning and chat allow up to 3 additional field or reference lookups per task. Library searches exclude selected inputs and identical copies. **Explore my data** shares matching text excerpts only when text sharing is enabled and the model requests them. It never attaches reference images. Planning and chat retain their separate image permission.
- 一次分析可能多次请求模型，自动修复和重试可能额外收费。取消无法撤回已经发出的请求。处理敏感资料前，先确认服务商的计费、记录和数据保留规则。
- 密钥只填入密钥框。若需移除已保存的密钥，请在原服务地址下勾选移除系统凭据并保存。若曾意外泄露密钥，请在服务商处停用并更换。
- 项目文件和隐藏目录 .workbench 可包含历史、脚本、运行日志、缓存与分析结果。草稿的 Windows 用户加密不覆盖这些文件。请检查要分享的项目、日志和截图。清除本机记录不会删除导出副本、外部备份或服务商记录。

## 遇到问题

- 文件校验失败时，请重新核验安装器或 ZIP 的摘要，再重新安装或解压到新目录。请勿在安装目录放置 .env 或其它个人配置。
- 首次下载失败时，请核对网络、代理、证书、磁盘空间以及目录写入权限。恢复后可点击「重试」。点击「查看日志」可查看本次启动记录，位置为 %LOCALAPPDATA%\DataLab\logs\startup.log。每次图形启动会覆盖上次日志，分享前请遮住个人路径和网络地址。受管理的电脑如有安装限制，请联系管理员。
- 如果 WebView2 补装失败，请核对网络及设备策略。已安装但无法显示时，可以使用微软安装程序修复运行时。官方下载页面为 https://developer.microsoft.com/microsoft-edge/webview2/
- 要检查安装，在该目录打开命令提示符，执行 "Start DataLab.cmd" --check。此操作会准备应用环境，并在临时目录核对本包的全部示例，不调用模型。已成功安装后，如需不联网检查应用依赖是否齐全，可使用 "Start DataLab.cmd" --check-offline。离线浏览与首次准备分析所需的项目依赖是两个独立过程。
- 升级前请关闭所有 DataLab 窗口，备份整个项目目录，包括隐藏目录 .workbench，以及 %LOCALAPPDATA%\DataLab\settings.json 和需要保留的示例项目。新旧版本共用偏好设置与示例副本。不要用不同版本同时编辑同一项目。回退时关闭新版，使用对应版本的项目备份。
- 重要的未提交输入请另存副本。本机草稿与 Windows 用户和项目原路径关联，移动到别处、换用户或使用旧版本时可能无法恢复草稿。
- 应用目录中的 .venv 是可重建的运行环境。用户设置及示例副本保存在 %LOCALAPPDATA%\DataLab，模型密钥由 Windows 凭据管理器保存，个人分析记录保存在各项目目录中。移除应用目录不会清除这些内容。
- 卸载前请关闭 DataLab。0.2.7 会清理本次安装创建的 .venv 中与首次记录一致的文件，移除空目录。项目环境、用户设置、密钥、示例副本和共享下载缓存会保留。旧版本遗留的目录不会被自动清理。
- 如果你添加或修改了文件，或 .venv 被替换、含链接或缺少有效清单，卸载后可能仍有文件。重新安装时请核对并移走需要保留的内容，或选择新的空目录。默认安装路径为 %LOCALAPPDATA%\Programs\DataLab\0.2.7。

## 数据和组件来源

- Palmer Penguins（CC0）　https://allisonhorst.github.io/palmerpenguins/
- nycflights13（CC0）　https://nycflights13.tidyverse.org/
- 内部版附加以下两份评估示例，外发前须移除。
- Grunfeld　https://vincentarelbundock.github.io/Rdatasets/doc/plm/Grunfeld.html
- CWRU Bearing Data Center　https://engineering.case.edu/bearingdatacenter/normal-baseline-data
- 包内附有 notices 目录，包含前端依赖及 uv 的许可文件。安装后 Python 组件信息见 .venv\Lib\site-packages 内的 dist-info 目录。

本预览包未经签名。请先核对独立渠道提供的摘要和来源。
