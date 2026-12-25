export type Language = 'zh' | 'en'
let current: Language = 'zh'

export function setLanguage(value: string | undefined) {
  current = value === 'en' ? 'en' : 'zh'
  document.documentElement.lang = current === 'en' ? 'en' : 'zh-CN'
}

export function english() {
  return current === 'en'
}

export function t(zh: string, en: string) {
  return english() ? en : zh
}

// Only workbench messages belong here. Project names, data and model content must remain verbatim.
const messages: Record<string, string> = {
  '新手指导状态未保存，请检查设置目录权限。':
    'Could not save the guide preference. Check permissions on the settings folder.',
  正在查阅项目资料: 'Looking up project references',
  正在查阅字段: 'Looking up fields',
  '查阅请求必须单独返回。': 'Return a single lookup request without other actions.',
  '查阅请求无效或次数已达上限。请缩小问题范围。':
    'The lookup was invalid or reached its limit. Narrow your question.',
  '本次不允许查阅这些资料。请检查项目资料共享设置。':
    'Reference lookup is unavailable. Check document sharing settings.',
  '请指定已选择的表及有效字段位置。': 'Specify a selected table and a valid field position.',
  '只能查阅已选择的表字段和已授权的项目资料。':
    'Only selected fields and authorised references are accessible.',
  '模型重复查阅相同内容，已停止。请具体说明要核对的内容。':
    'Stopped a repeated lookup. Specify what to check.',
  '样例预览已失效，请重新预览并确认本次要发送的样例。':
    'This sample preview has expired. Review and confirm the rows again before sharing.',
  // Task stages and status
  相同输入和方法: 'Same inputs and method',
  同一方法: 'Same method',
  项目历史: 'Project history',
  首次粗估: 'Initial estimate',
  探索数据: 'Explore data',
  项目概览: 'Project overview',
  推荐分析问题: 'Suggesting questions',
  设计方案: 'Designing a plan',
  准备数据: 'Preparing data',
  本地检查数据: 'Checking data locally',
  修复脚本错误: 'Fixing the script',
  'AI 正在修复脚本': 'AI is fixing the script',
  已锁定方案与数据指纹: 'Plan and input fingerprints locked',
  '准备独立的 Python 3.12 环境': 'Preparing an isolated Python 3.12 environment',
  '准备项目共享的 Python 3.12 环境': 'Preparing the shared project environment for Python 3.12',
  已取消等待项目环境: 'Stopped waiting for the project environment.',
  '项目依赖已变更，请核对版本后重试。': 'Project dependencies changed. Check the versions and try again.',
  '项目环境尚未同步完成，请修复运行环境。': 'The project environment is out of sync. Repair it before running again.',
  '同一软件包指定了多个版本，请修改依赖。': 'Multiple versions were requested for the same package. Review the dependencies.',
  准备环境: 'Preparing environment',
  根据上次报错修复脚本: 'Fixing the script based on the last error',
  'AI 正在修复上次脚本': 'AI is fixing the previous script',
  生成分析脚本: 'Generating analysis script',
  编写脚本: 'Writing script',
  '输出受限，缩小脚本批次': 'Output limit reached. Generating fewer steps at a time.',
  使用已保存的脚本重新计算: 'Recalculating with the saved script',
  准备运行脚本: 'Preparing to run the script',
  载入数据: 'Loading data',
  核对输出与统计表: 'Checking results and tables',
  保存图表: 'Saving charts',
  整理图表与解释: 'Preparing charts and explanations',
  整理解释: 'Preparing explanation',
  运行代码: 'Calculating',
  正在取消: 'Cancelling',
  已取消: 'Cancelled',
  已取消运行: 'Run cancelled',
  已取消方案设计: 'Planning cancelled',
  已取消追问: 'Follow-up cancelled',
  已取消探索: 'Exploration cancelled',
  已取消本地探索: 'Local exploration cancelled',
  正在整理已有证据: 'Reviewing available evidence',
  本地检查完成: 'Local checks complete',
  '未能生成建议，请重试。': 'Could not generate suggestions. Try again.',
  '内存或线程资源不足，请稍后重试。': 'Not enough memory or worker threads. Try again later.',
  '请求重复，请等待此条追问完成。': 'This follow-up is already running. Wait for it to finish.',
  '这条探索建议已失效，请重新探索。': 'This suggestion is out of date. Explore the data again.',
  本地探索: 'Local exploration',
  探索所选数据: 'Explore selected data',
  'AI 正在根据实算结果判断下一步': 'AI is reviewing results to decide the next step',
  正在核对探索脚本: 'Checking exploration script',
  'AI 正在编写本地探索脚本': 'AI is writing a local exploration script',
  根据本机计算结果推荐问题: 'Suggesting questions from local results',
  已完成本机探索: 'Local exploration complete',
  在本机运行探索脚本: 'Running the exploration script locally',
  正在修正探索脚本: 'Correcting exploration script',
  正在还原所选步骤的中间表: 'Restoring the selected step’s table',
  已停止追加探索: 'No further exploration',
  方案设计: 'Draft plan',
  等待方案: 'Waiting for a plan',
  分析完成: 'Analysis complete',
  正在查阅历史: 'Reviewing history',
  正在分析问题: 'Analyzing the question',
  '执行受限 Python 脚本': 'Running Python in the sandbox',
  设计中: 'Planning',
  待答复: 'Needs input',
  已有大纲: 'Outline ready',
  启动中: 'Starting',
  草稿: 'Draft',
  待确认: 'Review',
  执行中: 'Running',
  已完成: 'Complete',
  失败: 'Failed',
  未执行: 'Skipped',
  // Model provider and local settings
  '请选择中文或英文。': 'Choose Chinese or English.',
  '请核对模型名称。': 'Check the model name.',
  '请填写有效的模型名称。': 'Enter a valid model name.',
  '密钥格式无效，请检查空格和换行。': 'Invalid API key. Check for spaces or line breaks.',
  '无法读取 Windows 凭据，请检查凭据管理器。':
    'Could not read Windows credentials. Check Credential Manager.',
  '模型地址已变更，请重新提交。': 'The model endpoint changed. Submit again.',
  '保存的凭据格式无效，请重新输入密钥。': 'The saved key is invalid. Enter the API key again.',
  '请选择有效的记录共享范围。': 'Choose a valid row sharing option.',
  '无法读取 Windows 凭据或密钥格式无效。请检查凭据管理器并重新输入密钥。':
    'Could not read the Windows credential or the key is invalid. Check Credential Manager and enter the key again.',
  '语言设置未保存，请检查设置目录权限。':
    'Language preference could not be saved. Check permissions on the settings folder.',
  '请检查模型和数据共享开关。': 'Check the model and data sharing settings.',
  '请分别执行更换密钥和移除凭据。': 'Replace or remove the saved key one action at a time.',
  '请勿在地址或模型名称中填写密钥。': 'Do not include your API key in the endpoint or model name.',
  '请勿在系统提示词中填写密钥。': 'Do not include your API key in system prompts.',
  '请检查系统提示词，每项均应为文本。': 'Check the system prompts. Each entry must be text.',
  '配置未保存，原凭据未能恢复，请检查 Windows 凭据管理器。':
    'Settings were not saved and the previous credential could not be restored. Check Windows Credential Manager.',
  '配置未保存。无法写入设置文件，请检查目录权限或文件是否被占用。':
    'Could not write the settings file. Check folder permissions and whether the file is in use.',
  '配置未保存。无法更新 Windows 凭据，请检查凭据管理器。':
    'Settings were not saved. Could not update the Windows credential. Check Credential Manager.',
  '请先在设置中启用模型，再使用 AI 分析。': 'Enable a model in Settings before using AI analysis.',
  '请先启用 AI 接口': 'Enable a model in Settings first.',
  '模型服务连接失败，请检查网络及 API 地址。':
    'Could not connect to the model service. Check the network and API endpoint.',
  '请使用 HTTPS 或本机回环 HTTP 地址，不含凭据、查询参数、片段、空格或相对路径。':
    'Use HTTPS or a local loopback HTTP address without credentials, query parameters, fragments, spaces or relative paths.',
  '未读到有效的模型信息。请核对 API 地址以及服务商是否支持模型查询。':
    'No valid model information was returned. Check the API endpoint and whether the provider supports model lookup.',
  '模型信息接口拒绝访问，请检查该地址的 API 密钥及查询权限。':
    'Model lookup denied. Check the API key and permissions for this endpoint.',
  '模型查询过于频繁，请稍后重试。': 'Too many model lookup requests. Try again later.',
  '接口返回重定向，已停止。请直接填写最终服务地址。':
    'The service returned a redirect. Enter the final endpoint directly.',
  '连接模型信息接口失败，请核对地址、网络或证书。':
    'Model lookup failed. Check the endpoint, network and certificate.',
  '已找到模型，接口可用。尚未验证对话能力。':
    'Model found. The metadata endpoint works. Chat has not been tested.',
  '已连接模型信息接口，返回的列表中未找到所填模型。请核对模型名称。尚未验证对话能力。':
    'Connected to the metadata endpoint. The model was not listed. Check its name. Chat has not been tested.',
  '接口已响应，但没有按要求返回测试结果。请检查模型的 JSON 输出能力。':
    'The service responded but did not return the expected test result. Check JSON output support.',
  // Context limits and document coverage
  '模型未接受图片，已改用文字。请人工核实图片内容。':
    'The model did not accept images. Text was used instead. Check the images manually.',
  '未发送图片，请人工核实': 'Images not sent. Check them manually.',
  上下文长度超限: 'Context limit exceeded',
  '所选数据超出本次输入预算，已改发字段和统计摘要。本地计算仍使用完整输入。':
    'The selected data exceeded the input budget. Only fields and summary statistics were sent. Local calculations still use the full inputs.',
  '服务商拒绝了超长请求，已移除记录并用摘要重试。本地计算仍使用完整输入。':
    'The provider rejected the oversized request. Retried with summaries and no rows. Local calculations still use the full inputs.',
  '必要输入超出模型上下文，请缩小任务范围。':
    'Required inputs exceed the model context. Narrow the task.',
  '数据超出本次模型上下文，完整请求未发送。请减少选中的数据或在设置中选择摘要。':
    'The full request was not sent because it exceeded the context limit. Select less data or choose summaries in Settings.',
  '当前窗口无法容纳必要依据，未发送。请缩小任务范围、拆分阶段或核对模型上下文容量。':
    'The required evidence exceeds the context limit. Nothing was sent. Narrow the task, split it into stages or check the model context window.',
  '仅文字，图片未核实': 'Text only. Images not verified.',
  '文件不可用、加密或格式受损，请手动核对。':
    'The file is unavailable, encrypted or damaged. Check it manually.',
  '含图，未读取图像，请核对原页': 'Images were not read. Check the original page.',
  '仅查阅所附内嵌图片，未渲染整页':
    'Only the attached embedded images were available. The full page was not rendered.',
  '有图片未能解析，需手动核对': 'Some images could not be read. Check them manually.',
  '资料已移除或不属于项目文本。': 'This reference was removed or is not a project document.',
  '资料版本已改变，旧引用不能指向新内容。请重新查阅。':
    'The document has changed. Look it up again to refresh the citation.',
  '无法预览内嵌图片，请查看原文件。':
    'Could not preview the embedded image. Open the original file.',
  'PPTX 未找到可读取的幻灯片': 'No readable slides found in this PPTX file.',
  'PDF 未找到文字层，请手动粘贴研究说明':
    'No text layer found in this PDF. Paste the relevant description manually.',
  内嵌图片过大: 'Embedded image too large',
  图片过大: 'Image too large',
  无可查阅内容: 'No readable content',
  无法读取: 'Unable to read',
  '省略 project_overview，必要时按引用查阅': 'Project overview omitted. Available by reference.',
  '省略 dependent_runs，必要时按引用查阅': 'Dependent runs omitted. Available by reference.',
  '省略 previous_questions，必要时按引用查阅':
    'Previous questions omitted. Available by reference.',
  '省略 possibleJoins，必要时按引用查阅': 'Possible joins omitted. Available by reference.',
  '省略历史 messages': 'Earlier messages omitted',
  '省略历史 tables': 'Earlier tables omitted',
  '省略历史 figures': 'Earlier figures omitted',
  // Data types and previews
  表格: 'Table',
  记录: 'Records',
  数组: 'Array',
  图像: 'Image',
  音频: 'Audio',
  视频: 'Video',
  文本: 'Text',
  空间: 'Geospatial',
  网络: 'Network',
  数值: 'Numeric',
  日期: 'Date',
  类别: 'Categorical',
  布尔: 'Boolean',
  原始数据: 'Original data',
  所选中间表: 'Selected intermediate table',
  'h5py 存储顺序，MATLAB 逻辑轴顺序需核实':
    'Shown in h5py storage order. Verify the MATLAB axis order.',
  '引用、虚拟或外部数据集仅展示结构，需核对实际数据集。':
    'Only the structure of referenced, virtual or external datasets is shown. Check the underlying dataset.',
  '大数组仅展示结构，分析时请在本地分块读取。':
    'This large array has a structure-only preview. Read it locally in chunks.',
  '大变量仅展示结构，经典 MAT 加载单个变量需要足够内存。':
    'Only the structure is shown. Loading a classic MAT variable requires enough memory for the entire variable.',
  '此版本的 NPZ 仅显示变量名称，请在本地读取原数组。':
    'Only variable names are shown for this NPZ version. Read the original array locally.',
  '不支持需要反序列化 Python 对象的数组。':
    'Arrays requiring Python object deserialization are not supported.',
  '大数组仅展示结构，分析时请在本地读取原数组。':
    'This large array has a structure-only preview. Read the original array locally.',
  '仅列出所选变量和部分其他变量，文件中还有更多变量。':
    'Only the selected variable and some others are listed. More variables are available in the file.',
  '预览不支持外部存储、虚拟数据集或对象引用，请选择数值数组。':
    'External storage, virtual datasets and object references cannot be previewed. Choose a numeric array.',
  '数组较大，请在分析脚本中分块读取':
    'This array is large. Read it in chunks in the analysis script.',
  文件未包含可读取的二维数据: 'No readable two-dimensional data found.',
  '结构体字段预览。字段内容需在本地读取。': 'Structure fields only. Read their contents locally.',
  '稀疏矩阵仅预览局部，分析时读取原矩阵。':
    'This preview shows part of a sparse matrix. Analysis uses the original matrix.',
  '沿首轴展开，后续轴按 C 顺序排列。脚本可直接读取原数组。':
    'Flattened along the first axis, with other axes in C order. Scripts can read the original array.',
  '表格显示缩略图的像素值，原文件可供脚本使用。':
    'The table shows thumbnail pixels. Scripts can use the original file.',
  '表格预览前 60 秒的波形。': 'The table previews the first 60 seconds of the waveform.',
  '文件不包含可读取的视频画面，请检查文件或改用音频输入。':
    'No readable video frames found. Check the file or use audio input.',
  '预览媒体参数，分析时可读取视频帧。':
    'The preview shows media properties. Analysis scripts can read video frames.',
  暂不支持此格式: 'This format is not yet supported.',
  不支持此格式: 'Unsupported format',
  '路径必须位于项目目录，不能使用链接': 'Choose a path inside the project folder without links.',
  // Projects, navigation and editing
  '上次计算意外中断，请重新运行。': 'The last run was interrupted. Run it again.',
  '无法写入，当前只读。': 'Cannot write to this project. It is read-only.',
  '项目镜像写入失败，已保存到数据库': 'Saved to the database. Could not write the project mirror.',
  '项目数据库没有历史记录，请从备份恢复':
    'No history found in the project database. Restore a backup.',
  备份校验失败: 'Backup verification failed.',
  只允许恢复到空目录: 'Restore into an empty folder.',
  '历史数据库缺失，请先恢复备份': 'History database missing. Restore a backup first.',
  '无法识别项目版本，未改写原记录':
    'Unrecognized project version. The original records are unchanged.',
  '项目来自更新的工作台版本，仅供查看。':
    'This project was created by a newer version of DataLab and is read-only.',
  备份与原记录不一致: 'The backup does not match the original records.',
  '升级前备份失败，当前只读。': 'The pre-upgrade backup failed. This project is read-only.',
  '备份失败，当前只读。': 'Backup failed. This project is read-only.',
  '其他窗口已更新项目，请重新打开': 'Another window updated this project. Reopen it.',
  '记录已更新，请刷新': 'Records changed. Refresh to continue.',
  '这个步骤已变更，请重新选择。': 'This step has changed. Select it again.',
  '名称已被修改，请查看最新记录再试。':
    'The name has changed. Review the latest record and try again.',
  分析记录不存在: 'Analysis record not found.',
  此运行不包含所选步骤: 'The selected step is not part of this run.',
  输入版本不匹配: 'Input version mismatch.',
  '请输入 1 至 12 个字的显示名称，至少包含一个文字或数字。':
    'Enter a display name of 1 to 12 characters containing at least one letter or number.',
  步骤必须按原顺序包含每个操作一次: 'Include every operation exactly once, in its original order.',
  不可隐藏分叉点或创建空步骤: 'Cannot hide a branch point or create an empty step.',
  请选取已记录的相邻操作: 'Select adjacent recorded operations.',
  请按原顺序选择连续步骤: 'Select consecutive steps in their original order.',
  '这里有分叉，需保留共同步骤': 'This is a branch point. Keep the shared step.',
  '此处被其他运行引用，不能隐藏': 'Other runs use this step. It cannot be hidden.',
  '这里没有可复用的表，请选择已记录的数据输出':
    'No reusable table here. Select a recorded output table.',
  '分析问题已变化，请刷新后重试': 'The question changed. Refresh and try again.',
  '所选分析或分支已变化，请重新选择': 'The analysis or branch changed. Select it again.',
  '删除范围已变化，请重新查看并确认':
    'The affected records changed. Review and confirm the deletion again.',
  这组记录已恢复或不存在: 'These records were already restored or no longer exist.',
  '无法核实运行目录，未删除任何文件': 'Could not verify the run folder. No files were deleted.',
  '运行目录与分析记录不匹配，未删除任何文件':
    'The run folder does not match the analysis. No files were deleted.',
  文件不在工作台管理范围内: 'This file is not managed by DataLab.',
  '项目有任务正在生成或使用中间文件，请等待任务完成后再清理。':
    'A task is creating or using intermediate files. Wait for it to finish before cleanup.',
  '回收站记录已变化，请重新打开': 'Trash contents have changed. Reopen the trash.',
  '记录或文件已变化，请重新核对清理范围': 'Records or files changed. Review the cleanup again.',
  '操作失败，请查看输入和运行状态。': 'Operation failed. Check the inputs and run status.',
  未知的最近项目: 'Recent project not found.',
  '请使用不超过 24 个字的项目名称，可含中文、字母、数字和下划线。':
    'Use up to 24 characters for the project name. Chinese characters, letters, digits and underscores are allowed.',
  请先打开项目: 'Open a project first.',
  缺少草稿所属项目: 'The project for this draft is missing.',
  项目已切换: 'The active project has changed.',
  '这条项目知识已更改或删除，请重新查看。':
    'This project note has changed or been deleted. Review the latest notes.',
  '请填写有效的项目知识内容。': 'Enter text for this project note.',
  '该项目仍在运行，请在任务完成后维护环境。':
    'A task is running. Wait until it finishes before maintaining the environment.',
  请先从回收站恢复此分析: 'Restore this analysis from the trash first.',
  '数据已变化，不能预览旧方案': 'Data changed. The old plan cannot be previewed.',
  运行版本不符: 'Run version mismatch.',
  不支持导出此文件: 'This file cannot be exported.',
  未知操作: 'Unknown action.',
  请先构建前端: 'Build the interface first.',
  请至少选择两个不同的位置或运行版本: 'Select at least two different steps or run versions.',
  请先选择分析节点: 'Select an analysis step first.',
  来源分析记录不存在: 'Source analysis not found.',
  '文件不存在，请刷新项目。': 'File not found. Refresh the project.',
  文件中没有可读取的数据集: 'No readable dataset in this file.',
  '数据集发生变化，请重新选择': 'The dataset changed. Select it again.',
  请输入分析问题: 'Enter an analysis question.',
  请先选择参与分析的数据文件: 'Select data files to analyze first.',
  // Plans and follow-ups
  '模型没有返回可用的问题建议，请重试。': 'The model returned no usable questions. Try again.',
  '模型返回的问题与上一批重复，已保留原建议。请补充研究方向后再试。':
    'The suggestions repeated the previous set. The originals were kept. Add a direction and try again.',
  要修改的步骤不属于当前分析: 'This step is not part of the current analysis.',
  没有可复用的中间表: 'No intermediate table is available for reuse.',
  请明确选择要沿用的步骤和输出表: 'Choose the step and output table to reuse.',
  来源版本不符: 'Source version mismatch.',
  '阶段记录不完整，请回到上一阶段检查结果。':
    'Incomplete stage history. Check the previous stage results.',
  '前序阶段的数据或版本不一致，请回到原阶段核对。':
    'An earlier stage uses different data or a different version. Check the original stage.',
  '要修改的步骤属于前序阶段，请选择对应阶段再修改。':
    'This step belongs to an earlier stage. Select that stage to edit it.',
  来源脚本无法验证: 'Could not verify the source script.',
  没有可复用的预处理数据: 'No preprocessed data is available for reuse.',
  请先完成原方案: 'Finish the original plan first.',
  当前阶段尚未完成或已经是最后阶段: 'This stage is incomplete or is already the final stage.',
  '下一阶段已经建立，请在历史中打开对应记录':
    'The next stage already exists. Open it from History.',
  '所选中间表已失效，请重新选择。': 'The selected table is out of date. Select it again.',
  '末步有多个输出，请从需要的中间表继续分析。':
    'The final step has multiple outputs. Choose the table to continue from.',
  '该任务已更新，请查看当前进度': 'This task changed. Check its current progress.',
  待确认事项已经变更: 'The question awaiting confirmation changed.',
  请填写本次决定: 'Enter your decision.',
  '原数据已变化，请从最新数据创建新问题。':
    'The source data changed. Create a new question from the latest data.',
  '当前已有大纲，需要细化本阶段的具体步骤。请重试。':
    'An outline already exists. This stage needs detailed steps. Try again.',
  '方案引用了不可验证的中间步骤，请重新选择起点':
    'The plan references a step that cannot be verified. Choose a new starting point.',
  此记录已被引用或正在运行: 'This record is in use or running.',
  已采纳的方案只能创建分支: 'Create a branch to change an approved plan.',
  '草稿已更新，请刷新': 'The draft changed. Refresh to continue.',
  请等待方案或运行完成: 'Wait for planning or execution to finish.',
  '请填写方案名称、步骤名称和计算规则': 'Enter a plan name, step names and calculation rules.',
  '原始文件已变化，旧结果保留。请找回原文件或基于最新数据创建新问题。':
    'An input file changed. Earlier results were kept. Restore the file or start a new question with the latest data.',
  '该方案已在后台任务中。': 'This plan already has a background task.',
  请先生成分析方案: 'Generate a plan first.',
  该提案已更新或已提交: 'This proposal was updated or already submitted.',
  '请先修改并重新确认分析方案。': 'Revise and confirm the plan again.',
  请确认新增依赖: 'Confirm the additional dependencies.',
  '方案已变更，请重新确认': 'The plan changed. Confirm it again.',
  '旧版预设草稿需要先让 AI 重新设计，确认后再运行。':
    'Ask AI to redesign this legacy draft, then confirm and run it.',
  '旧版预设没有保存脚本，请让 AI 重新设计方案。':
    'This legacy preset has no saved script. Ask AI to redesign the plan.',
  '模型解释格式不完整，已保留脚本计算结果。':
    'The explanation was incomplete. Calculated results were kept.',
  '模型解释暂时不可用，已保留脚本计算结果。':
    'The explanation is unavailable. Calculated results were kept.',
  请等待方案设计完成: 'Wait for planning to finish.',
  所选位置已改变: 'The selected position changed.',
  '无法核对原始数据，仅使用历史记录。': 'Source data could not be verified. Using history only.',
  '当前只能查阅历史。请先核对原始文件和所选步骤。':
    'Only history is available. Check the original files and selected step.',
  '模型重复查阅同一段历史，已暂停。请指定要核对的步骤或问题。':
    'The model repeatedly looked up the same history. Specify the step or question to check.',
  '模型多次查阅历史后仍未给出答复。请缩小提问范围。':
    'The model did not answer after several history lookups. Narrow the question.',
  '分析已移除，本次回复没有保存': 'The analysis was removed. This reply was not saved.',
  '待确认问题没有有效的适用范围。请重试。': 'The clarification has an invalid scope. Try again.',
  '阶段大纲中有空白或重复的名称。请重试。':
    'The outline contains blank or duplicate stage names. Try again.',
  '模型未明确说明是否需要更改分析方法。请核对方案后重试。':
    'The model did not clarify whether the method needs to change. Check the plan and try again.',
  '脚本步骤格式有误。请按 ordered_ops 输出完整的 blocks 数组。':
    'Invalid script steps. Return a complete blocks array in ordered_ops order.',
  '没有返回唯一可用的脚本。请按 ordered_ops 输出完整的 blocks 数组。':
    'Expected one usable script. Return a complete blocks array in ordered_ops order.',
  // Temporary exploration and stored tables
  '探索请求必须单独返回，不能与结论或方案混合。':
    'An exploration request must be separate from a conclusion or plan.',
  '已达到探索上限，模型仍请求计算。请缩小问题范围。':
    'The model requested more calculations after reaching the exploration limit. Narrow the question.',
  '需要返回有效的 measures 和 code': 'Expected valid measures and code.',
  脚本及指标名称不能为空: 'Scripts and metric names cannot be empty.',
  指标键重复: 'Duplicate metric key.',
  来源表序号或字段不匹配: 'Source table index or field mismatch.',
  '原文件已变更，请重新探索。': 'The original file changed. Explore again.',
  脚本执行错误: 'Script execution failed.',
  缺少有效的数值结果: 'No valid numeric results.',
  'metrics 和 measures 的键必须一致': 'The keys in metrics and measures must match.',
  '指标必须为有限数值，检查分母、缺失或字符串':
    'Metrics must be finite numbers. Check denominators, missing values and strings.',
  '请汇总后再返回指标，不要返回单个样本或标识符':
    'Only return aggregated metrics. Do not return individual samples or identifiers.',
  脚本语法无效: 'Invalid script syntax.',
  '选中的中间表不可用，不能用原表替代。':
    'The selected intermediate table is unavailable. The original table cannot be substituted.',
  '探索中的输入文件已改变，结果未采用。请重新选择数据。':
    'An input changed during exploration. Results were discarded. Select the data again.',
  '中间表已改变，请从所选步骤重新开始探索。':
    'The intermediate table changed. Explore again from the selected step.',
  '本次临时探索已结束，请根据现有结果完成任务。':
    'This temporary exploration has ended. Use the available results.',
  探索字段不正确: 'Invalid exploration fields.',
  请简要说明本轮探索目的: 'Briefly describe the purpose of this round.',
  与已尝试的脚本重复: 'This script was already attempted.',
  '本地探索脚本未通过检查，基础检查已保留。':
    'The exploration script failed validation. Basic checks were kept.',
  '请在原项目中保存探索。': 'Save this exploration in its original project.',
  '这次临时探索已结束或不在当前项目。请重新探索。':
    'This temporary exploration ended or belongs to another project. Explore again.',
  '缺少探索的来源位置，请从原步骤重新探索。':
    'The exploration source is missing. Explore again from the original step.',
  '探索的来源表与所选分析不匹配。': 'The source table does not match the selected analysis.',
  '探索的来源表与所选步骤不匹配。': 'The source table does not match the selected step.',
  '来源问题已改变。': 'The original question changed.',
  '探索使用的中间表已改变，请重新探索。':
    'The intermediate table used for exploration changed. Explore again.',
  '来源脚本已变化，请从原步骤重新探索。':
    'The source script changed. Explore again from the original step.',
  '参与探索的数据选择已变化。': 'The data selected for exploration changed.',
  '探索来源已变化，请重新探索。': 'Exploration inputs changed. Explore again.',
  '数据集已不存在。': 'The dataset no longer exists.',
  '所选工作表或变量已更改，请重新探索。': 'The worksheet or variable changed. Explore again.',
  '没有可保留的完整探索记录。': 'No complete exploration is available to save.',
  '探索步骤缺少目的或脚本。': 'An exploration step lacks a purpose or script.',
  '探索缺少对应的指标。': 'Expected exploration metrics are missing.',
  '探索指标与脚本声明不一致。': 'The exploration metrics do not match the script.',
  复算指标与原步骤不一致: 'Recalculated metrics differ from the original step.',
  复算指标不是有限数值: 'Recalculated metrics are not finite.',
  '已保存本地探索结果，未重新计算。': 'Saved local exploration results without recalculating.',
  '探索时使用的运行环境已改变，请重新探索。': 'The exploration environment changed. Explore again.',
  '临时探索标识无效。': 'Invalid temporary exploration ID.',
  '探索来源不完整，请重新探索。': 'Exploration sources are incomplete. Explore again.',
  '已保存的探索记录已删除或改变，请检查回收站。':
    'The saved exploration changed or was deleted. Check the trash.',
  '已保存的探索记录已删除，请重新探索。': 'The saved exploration was deleted. Explore again.',
  '探索记录不完整，请重新探索。': 'The exploration record is incomplete. Explore again.',
  本步未保留完整的数据表: 'This step did not retain a complete table.',
  '完整中间表已清理或损坏，需要先确认复算':
    'The full intermediate table was cleared or damaged. Confirm recalculation first.',
  请先调大项目中间表缓存上限: 'Increase this project’s intermediate table cache limit first.',
  原环境锁缺失或已变化: 'The original environment lock file is missing or changed.',
  原脚本已变化: 'The original script changed.',
  脚本内容不匹配: 'The script content does not match.',
  无法验证旧记录: 'Could not verify the earlier record.',
  复算依赖不匹配: 'The dependencies do not match the original run.',
  '复算结果与原始版本不同，未替换历史':
    'Recalculated results differ from the original. History was not replaced.',
  // Model response validation
  '模型回复不是一个完整的 JSON 对象。请重试或更换支持 JSON 的模型。':
    'The reply is not a complete JSON object. Try again or choose a model that supports JSON.',
  '模型回复包含重复字段，无法确定取值。请重试。':
    'The reply has conflicting duplicate fields. Try again.',
  '模型返回了无效数值。请重试。': 'The model returned an invalid number. Try again.',
  '模型回复嵌套过深，未采纳。请分阶段提问。':
    'The reply was too deeply nested to use. Ask in stages.',
  '模型只返回了推理过程，未提供完整答复。请检查输出上限或更换模型。':
    'The model returned reasoning without a final answer. Check the output limit or choose another model.',
  '模型回复为空。请检查模型是否支持文本输出后重试。':
    'The reply was empty. Check text output support and try again.',
  '模型回复过大，未采纳。请分阶段处理或减少一次要求的内容。':
    'The reply was too large to use. Split the task into stages or request less at once.',
  '模型接口响应过大，未采纳。请缩小本次任务或分阶段处理。':
    'The API response was too large to use. Narrow the task or split it into stages.',
  '接口没有返回有效的 JSON。请检查接口地址和模型配置。':
    'The endpoint returned invalid JSON. Check the API endpoint and model settings.',
  '模型服务未完成本次请求。请检查接口和模型配置。':
    'The service did not complete the request. Check the endpoint and model settings.',
  '模型接口没有返回可用答复。请检查 Chat Completions 接口配置。':
    'The model returned no usable reply. Check the Chat Completions endpoint settings.',
  '模型输出被截断，未采纳不完整内容。请改为分阶段规划或缩小当前任务。':
    'The model output was cut off and discarded. Split the plan into stages or narrow this task.',
  '模型未能回答这次请求。请调整问题或检查服务限制。':
    'The model could not answer this request. Rephrase the question or check service limits.',
  '模型没有完成文本回复。请检查模型是否支持 Chat Completions 文本输出。':
    'No complete text reply was returned. Check Chat Completions text output support.',
  '模型返回了非文本内容。请改用支持文本输出的模型。':
    'The model returned non-text content. Select a model that supports text output.',
  '请让模型只返回一份分析方案、一份大纲或一个待确认问题。':
    'Request exactly one plan, outline or clarification question.',
  '模型未返回唯一的分析方案。请重试。': 'Expected exactly one analysis plan. Try again.',
  '模型的方案结构无效，未创建分析。请重试。':
    'Invalid plan structure. No analysis was created. Try again.',
  '模型的历史查询条件无效。请指定要查阅的问题或步骤后重试。':
    'Invalid history query. Specify a question or step and try again.',
  '模型对后续步骤的指向不清。请指定要操作的步骤。':
    'The model did not identify the next step clearly. Specify the step.',
  '模型的历史引用格式无效。请重新提问。': 'Invalid history reference. Ask again.',
  '模型的步骤列表无效。请重新选择步骤。':
    'The model returned an invalid step list. Select the steps again.',
  '拆分或合并需要明确指定至少两个连续操作。请重新选择步骤。':
    'Select at least two consecutive operations to split or merge.',
  '模型没有返回可用的问题列表。初查已保留，请重新探索。':
    'No usable questions were returned. The initial checks were kept. Explore again.',
  // Sandbox, output and chart editing
  '返回的脚本与失败版本相同，请根据报错修改代码。':
    'The script is identical to the failed version. Revise it using the error details.',
  '修复可能改变计算逻辑，已暂停。请核对并重新确认方案。候选脚本已保存到运行目录。':
    'Paused because the fix may change the calculation. Review and confirm the plan again. The proposed script was saved in the run folder.',
  '返回的脚本与确认步骤不符，请重新生成':
    'The script does not match the approved steps. Generate it again.',
  脚本缺失操作: 'The script is missing an operation.',
  步骤清单与批准的操作不符: 'The step list does not match the approved operations.',
  非法输出端口: 'Invalid output port.',
  输出写入未完成: 'Output was not fully written.',
  步骤状态或顺序不匹配: 'Step status or order mismatch.',
  '仅允许标准软件包名称和可选的 == 版本号':
    'Use a standard package name, optionally followed by == and a version.',
  '环境锁文件包含非 PyPI 来源': 'The environment lock file contains a source outside PyPI.',
  未知软件源: 'Unknown package source.',
  无效的输出名: 'Invalid output name.',
  '指标名称或数值不能为空白，缺失值请使用 None。':
    'Metric names and values cannot be blank. Use None for missing values.',
  '图表和统计表需要非空文字标题。': 'Charts and tables need nonempty text titles.',
  '图表缺少 traces 字典列表': 'Missing chart traces. Provide a list of objects.',
  图表暂无数据: 'No data to plot.',
  '请给每个图表系列指定有效的文字类型 type。': 'Set a valid text type for each chart series.',
  '图表 layout 必须为字典': 'Chart layout must be an object.',
  '统计表的文件名缺失或与输出顺序不符。请使用 table 登记。':
    'Table filename missing or out of order. Register tables using table.',
  'metrics 仅接受有限数值、布尔值、文本或 None，批量结果请用 table。':
    'Metrics accept finite numbers, booleans, text or None. Use table for multiple rows.',
  'checks 应为文字列表。': 'Checks must be a list of strings.',
  '图表暂无可显示数据，请检查筛选条件和 traces。':
    'No chart data to display. Check filters and traces.',
  '统计表列表格式有误。': 'Invalid table list.',
  'answer 应为文字。': 'The answer must be text.',
  '请核对步骤和结果结构。': 'Check the structure of the steps and results.',
  '原文件已改变，请重新生成方案。': 'An original file changed. Generate the plan again.',
  '暂无可显示数据。请核对筛选条件、变量或分析范围。':
    'No data to display. Check the filters, variables or analysis scope.',
  '脚本没有生成可核对的结果，请按方案登记 metrics、table 或 chart。':
    'The script produced no verifiable output. Register metrics, a table or a chart as planned.',
  '统计表缺少列名。请保留列名，或在 checks 中说明暂无数据。':
    'Table headers are missing. Keep column names or explain missing data in checks.',
  '此表无法转为 Excel，可使用 CSV。': 'Unable to convert this table to Excel. Use CSV instead.',
  '无法设置受限环境目录权限。请在本机 NTFS 磁盘上创建项目。':
    'Could not set sandbox permissions. Create the project on a local NTFS drive.',
  '无法创建 AppContainer 身份': 'Could not create the AppContainer identity.',
  '脚本超时，已结束运行': 'The script timed out and was stopped.',
  '仅支持 Windows AppContainer': 'A Windows AppContainer is required.',
  项目环境尚未准备好: 'The project environment is not ready.',
  '绘图脚本语法无效。原图已保留，请重试。':
    'Invalid chart script syntax. The original chart was kept. Try again.',
  '绘图脚本必须只输出一张图。原图和计算结果已保留。':
    'The script must produce exactly one chart. The original chart and results were kept.',
  '新图缺少标题、数据系列或图形类型。原图已保留。':
    'The new chart lacks a title, data series or chart type. The original chart was kept.',
  请填写绘图修改要求: 'Describe the chart changes.',
  请选择已完成分析中的图表: 'Choose a chart from a completed analysis.',
  图表不属于当前分析: 'This chart does not belong to the current analysis.',
  没有可用的绘图数据: 'No chart data available.',
  图表版本不存在: 'Chart version not found.',
  '分析已变更，请重新选择图表': 'The analysis changed. Select the chart again.',
  // Draft recovery
  缺少草稿内容: 'Draft content missing.',
  草稿类型无效: 'Invalid draft type.',
  问题草稿应为文本: 'Question drafts must contain text.',
  草稿内容无效: 'Invalid draft content.',
  绘图草稿关联的图表版本无效: 'The chart draft references an invalid chart version.',
  方案草稿缺少分析步骤: 'The plan draft has no analysis steps.',
  草稿应为文本: 'The draft must be text.',
  '这份恢复副本无法读取。项目可能已移动，或副本已损坏。':
    'Cannot read this recovery copy. The project may have moved or the copy may be damaged.',
  '另一窗口正在保存草稿，请稍后重试。': 'Another window is saving drafts. Try again later.',
  '项目只读，无法写入恢复副本。': 'This project is read-only. A recovery copy cannot be saved.',
  'Windows 加密不可用，未保存本机草稿。':
    'Windows encryption is unavailable. Local drafts were not saved.',
  '另一窗口已更改这些草稿。未覆盖已有副本，请先保留当前输入。':
    'Another window changed these drafts. Existing copies were kept. Save your current input separately first.',
  '原项目目录已被替换，未写入草稿。':
    'The original project folder was replaced. Drafts were not saved.',
  // Repair diagnostics
  脚本执行: 'Script execution',
  '图表的 traces 必须是字典列表': 'Chart traces must be a list of objects.',
  'traces 需要真实可显示数据。没有可画的结果时在 checks 中说明原因。':
    'Traces need displayable data. Explain empty results in checks.',
  '图表的每个系列都要给出文字类型 type': 'Provide a text type for every chart series.',
  'table 和 chart 的标题必须是非空文字': 'Table and chart titles must be nonempty strings.',
  'metrics 中只放单个值，批量结果请用 table':
    'Use metrics for single values and table for multiple rows.',
  '请减少汇总指标数量，批量结果请用 table':
    'Reduce the number of summary metrics. Use table for multiple rows.',
  'checks 每项都应为文字': 'Each check must be text.',
  'answer 应为文字': 'The answer must be text.',
  '请登记 metrics、table 或 chart': 'Register metrics, a table or a chart.',
  '请核对 ordered_ops 中的 op_id 和顺序': 'Check the op_id values and order in ordered_ops.',
  '请按 ordered_ops 输出完整的 blocks 数组': 'Return a complete blocks array in ordered_ops order.',
  '请仅返回完整的 JSON 对象': 'Return a complete JSON object only.',
  不要重复提交原脚本: 'Do not resubmit the original script.',
  请检查类型转换及缺失值处理: 'Check type conversions and missing values.',
  '请先按确认的口径汇总数组，仅对单元素结果使用 .item()':
    'Aggregate arrays as approved. Use .item() only for single-element results.',
  '请核实数据类型、操作顺序和计算规则。':
    'Check data types, operation order and calculation rules.',
  '请检查上次脚本和输出格式。详细诊断仅在本机查看。':
    'Check the previous script and output format. Detailed diagnostics are available locally only.',
}

// Match complete system templates only. Preserve opaque titles, filenames and provider details.
const progressStages: [RegExp, string][] = [
  [
    /^沿用前 (\d+) 个操作，仅为后续步骤生成脚本$/,
    'Reusing the first $1 operations. Writing code for the remaining steps.',
  ],
  [/^编写脚本 · 第 (\d+)[–-](\d+) 步，共 (\d+) 步$/, 'Writing script · Steps $1–$2 of $3'],
  [/^编写脚本 · 第 (\d+) 步，共 (\d+) 步$/, 'Writing script · Step $1 of $2'],
  [/^AI 正在修复脚本 · (\d+\/\d+)$/, 'AI is fixing the script · $1'],
  [/^修复脚本错误 · (\d+\/\d+)$/, 'Fixing the script · $1'],
  [/^运行代码 · 重试 (\d+\/\d+)$/, 'Calculating · Retry $1'],
  [/^正在本机执行第 (\d+) 轮探索$/, 'Running local exploration · Round $1'],
  [/^第 (\d+) 轮探索完成$/, 'Exploration round $1 complete'],
  [/^已保留 (\d+) 轮本机计算及其脚本。$/, 'Saved local calculations and scripts from $1 rounds.'],
]
const numbered: [RegExp, string][] = [
  ...progressStages,
  [
    /^模型信息接口返回 HTTP (\d{3})，请核对服务地址和模型名称。$/,
    'Model lookup returned HTTP $1. Check the endpoint and model name.',
  ],
  [
    /^模型接口返回 HTTP (\d{3})。请核对地址、密钥、模型和上下文长度。$/,
    'The model API returned HTTP $1. Check the endpoint, key, model and context limit.',
  ],
  [
    /^背景按任务选取 (\d+\/\d+) 段，原文保存在项目内$/,
    'Included $1 background sections. The original remains in the project.',
  ],
  [
    /^documents 按相关度保留 (\d+\/\d+) 项，未覆盖全部内容$/,
    'Only the most relevant documents were included ($1).',
  ],
  [
    /^findings 按相关度保留 (\d+\/\d+) 项，未覆盖全部内容$/,
    'Only the most relevant findings were included ($1).',
  ],
  [
    /^(.+) 保留所有字段名，其中 (\d+) 列仅保留类型$/,
    '$1 · All column names retained. Only types included for $2 columns.',
  ],
  [
    /^暂时无法读取第 (\d+) 步结果。请检查临时目录的访问权限或文件占用情况。$/,
    'Could not read results for step $1. Check temporary folder permissions and whether any files are in use.',
  ],
  [
    /^图表或文字结果超过 ([\d,]+) 字节，未采纳。请将明细另存为统计表，仅在图上绘制必要的数据点，或分阶段分析。$/,
    'The chart or text exceeded $1 bytes and was discarded. Save details as a table, plot fewer points or split the analysis into stages.',
  ],
  [
    /^指标超过 ([\d,]+) 项，批量结果请用 table 输出。$/,
    'More than $1 metrics. Use table for multiple rows.',
  ],
  [/^应按 ordered_ops 返回 (\d+) 个代码块。$/, 'Expected $1 code blocks in ordered_ops order.'],
  [
    /^第 (\d+) 步「(.+)」的 op_id 缺失或顺序不符。$/,
    'Step $1 “$2” is missing op_id or is out of order.',
  ],
  [/^第 (\d+) 步「(.+)」缺少有效的 source 代码。$/, 'Step $1 “$2” lacks valid source code.'],
  [
    /^第 (\d+) 步「(.+)」的输出仍被截断。请将这一步拆开后再运行。$/,
    'Output for step $1 “$2” is still truncated. Split this step and run again.',
  ],
  [/^受限进程退出，状态码 (-?\d+)$/, 'Sandbox process exited with status $1.'],
  [/^创建 AppContainer 失败 (-?\d+)$/, 'AppContainer creation failed with code $1.'],
  [
    /^方案依据 (.+) 已更新，请核对资料并重新确认方案。$/,
    'Source $1 changed. Review the material and confirm the plan again.',
  ],
  [/^需要修改方案后重新确认。(.+)$/, 'Revise and confirm the plan again. $1'],
  [/^准备依赖失败\n([\s\S]+)$/, 'Could not prepare dependencies.\n$1'],
]

const labels: Record<string, string> = {
  分析方案: 'analysis plan',
  阶段大纲: 'outline',
  待确认问题: 'clarification',
  方案名称: 'plan name',
  方案概述: 'plan summary',
  清洗规则: 'cleaning rules',
  分析目标: 'analysis goal',
  项目背景: 'project background',
  软件包用途: 'package purpose',
  追问答复: 'follow-up answer',
  追问类型: 'follow-up type',
  结果解释: 'explanation',
  脚本: 'script',
  绘图修改说明: 'chart update request',
  路径对比说明: 'comparison explanation',
  名称: 'name',
  概述: 'summary',
  步骤: 'step',
  标题: 'title',
  计算规则: 'calculation rules',
  依据: 'rationale',
  风险: 'risks',
  公式: 'formula',
  符号: 'symbols',
  子操作: 'operation',
  预览: 'preview',
  依赖: 'dependency',
  用途: 'purpose',
  阶段: 'stage',
  前序阶段: 'prerequisite',
  问题: 'question',
  影响: 'impact',
  选项: 'options',
  适用范围: 'scope',
  目标: 'goal',
  问题名称: 'question title',
  清洗标题: 'cleaning title',
  复用位置: 'reuse point',
}

function translated(value: string) {
  return Object.hasOwn(messages, value) ? messages[value] : value
}

function modelField(path: string) {
  const out: string[] = []
  while (path) {
    const number = /^(?:第 )?(\d+) (?:步)?/.exec(path)
    if (number) {
      out.push(number[0].startsWith('第') ? 'step ' + number[1] : number[1])
      path = path.slice(number[0].length)
      continue
    }
    const field = Object.keys(labels).find((key) => path.startsWith(key))
    if (!field) return ''
    out.push(labels[field])
    path = path.slice(field.length).trimStart()
  }
  return out.join(' ')
}

function numberedText(value: string) {
  for (const [pattern, result] of numbered) {
    if (pattern.test(value)) return value.replace(pattern, result)
  }
  return translated(value)
}

// Older runs may store a worker traceback (including the failing source line)
// instead of a short diagnostic. Keep the exception type, never the stack.
function hasTrace(value: string) {
  return /Traceback \(most recent call last\)|\bFile ["'][^\r\n]+["'], line \d+|^```/m.test(value)
}

export function activityLog(lines: string[], node) {
  // The worker's stdout can contain arbitrary text, including generated source.
  // Show only known workbench events and the separate failure diagnostic.
  const items = lines.filter(
    (line) =>
      Object.hasOwn(messages, line) || progressStages.some(([pattern]) => pattern.test(line)),
  )
  if (node?.error && items.at(-1) !== node.error) items.push(node.failure_summary || node.error)
  return items.map(systemText).join('\n')
}

export function systemText(value: string) {
  if (!value || typeof value !== 'string') return value
  if (/^运行代码(?: · 重试 \d+\/\d+)?$/.test(value) && !english())
    return value.replace('运行代码', '正在计算')
  if (hasTrace(value)) {
    const kind = value.match(/\b[A-Za-z]+(?:Error|Exception)\b/g)?.at(-1)
    return (
      (kind ? kind + ' · ' : '') +
      t('操作未完成，请核对输入数据和计算规则。', 'Check the input data and calculation rules.')
    )
  }
  value = value.replace(
    /^编写脚本 · 第 (\d+)[–-]\1 步，共 (\d+) 步$/,
    '编写脚本 · 第 $1 步，共 $2 步',
  )
  if (!english()) return value
  if (Object.hasOwn(messages, value)) return messages[value]
  if (!/[\u4e00-\u9fff]/.test(value)) return value
  const formatted = numberedText(value)
  if (formatted !== value) return formatted
  const preview =
    /^(?:(.+) )?表格仅预览前 ([\d,]+) 行、前 ([\d,]+) 列。分析脚本可读取原始文件。$/.exec(value)
  if (preview) {
    const [, prefix, rows, cols] = preview
    return (
      (prefix ? translated(prefix) + ' ' : '') +
      'Preview limited to the first ' +
      rows +
      ' rows and ' +
      cols +
      ' columns. Scripts can read the original file.'
    )
  }
  const missing = /^模型没有返回有效的(.{1,50})。请重试。$/.exec(value)
  if (missing) {
    const field = modelField(missing[1])
    if (field) return 'The model returned invalid or missing content for ' + field + '. Try again.'
  }
  const schema =
    /^模型返回的(.{1,128}?)(缺失|格式无效|无效，阶段名称须唯一，且只能依赖已列出的前序阶段)。请重试。$/.exec(
      value,
    )
  if (schema) {
    const path = modelField(schema[1])
    if (path) {
      const reason =
        schema[2] === '缺失'
          ? 'missing'
          : schema[2] === '格式无效'
            ? 'invalid'
            : 'invalid. Stage names must be unique and may depend only on earlier stages'
      return 'The ' + path + ' in the model reply is ' + reason + '. Try again.'
    }
  }
  const probe =
    /^本地探索脚本未通过检查，基础检查已保留。(.+?)。(?:本次探索已结束，请依据已核实结果作答。|请修正后重试一次。)$/.exec(
      value,
    )
  if (probe)
    return messages['本地探索脚本未通过检查，基础检查已保留。'] + ' ' + translated(probe[1])
  const retry = /^自动重试 (\d+) 次后仍未完成。([\s\S]*)$/.exec(value)
  if (retry)
    return 'Still incomplete after ' + retry[1] + ' automatic retries. ' + numberedText(retry[2])
  if (value.startsWith('输出格式错误。'))
    return 'Invalid output format. ' + translated(value.slice('输出格式错误。'.length))
  const diagnostic = /^第 (\d+) 步「(.+?)」 · (.+)$/.exec(value)
  if (diagnostic)
    return (
      'Step ' +
      diagnostic[1] +
      ' “' +
      diagnostic[2] +
      '” · ' +
      diagnostic[3].split(' · ').map(translated).join(' · ')
    )
  if (/^[a-zA-Z]+Error · /.test(value)) return value.split(' · ').map(translated).join(' · ')
  return value
}

// The original findings are shared with stored plans. Translate only local preflight
// templates, without modifying the source, field names, values or model-written text.
export function findingText(fact): string {
  const text = fact?.text ?? ''
  if (!english() || typeof text !== 'string' || fact?.kind === 'script') return text
  const [field, group] = Array.isArray(fact?.fields) ? fact.fields : []
  const metrics = fact?.metrics || {}
  const count = (n: number, name: string, plural = name + 's') =>
    n.toLocaleString('en-US') + ' ' + (n === 1 ? name : plural)
  const numbers = (...values: unknown[]) => values.every(Number.isFinite)
  switch (fact?.kind) {
    case 'scope': {
      if (numbers(fact.rows, metrics.columns, metrics.duplicates)) {
        const suffix = /^[\d,]+ 行 · [\d,]+ 列 · [\d,]+ 行完全重复。([\s\S]*)$/.exec(text)
        if (!suffix) return text
        const summary = [
          count(fact.rows, 'row'),
          count(metrics.columns, 'column'),
          count(metrics.duplicates, 'duplicate row'),
        ].join(' · ')
        return suffix[1] ? summary + '. ' + systemText(suffix[1]) : summary
      }
      const native = /^(数组|图像|音频|视频)(?= · |$)/.exec(text)
      if (!native) return text
      // A variable name may itself contain the delimiter or a translated keyword.
      const prefix = native[1] + (fact.key ? ' · ' + fact.key : '')
      if (!text.startsWith(prefix)) return text
      const parts = text.slice(prefix.length).split(' · ')
      const last = parts.length - 1
      if (last > 0) parts[last] = systemText(parts[last])
      return translated(native[1]) + prefix.slice(native[1].length) + parts.join(' · ')
    }
    case 'join': {
      const entries = metrics.counts
      if (
        !field ||
        !Array.isArray(entries) ||
        !entries.length ||
        !entries.every((x) => typeof x?.name === 'string' && numbers(x.rows, x.unique, x.missing))
      )
        return text
      const details = entries
        .map(
          (x) =>
            x.name +
            ' · ' +
            [
              count(x.rows, 'row'),
              count(x.unique, 'distinct non-null value'),
              count(x.missing, 'missing row'),
            ].join(', '),
        )
        .join(' / ')
      return (
        'Shared field ' +
        field +
        ' · ' +
        details +
        '. Verify its meaning and how records match before joining.'
      )
    }
    case 'missing': {
      if (!field || !numbers(metrics.missing, metrics.rate)) return text
      const rate = /（([\d.]+%)）$/.exec(text)?.[1] || (metrics.rate * 100).toFixed(2) + '%'
      return field + ' is missing in ' + count(metrics.missing, 'row') + ' (' + rate + ')'
    }
    case 'rare': {
      if (!field || !numbers(metrics.rare_groups, metrics.rare_rows)) return text
      return (
        field +
        ' · ' +
        count(metrics.rare_groups, 'category', 'categories') +
        (metrics.rare_groups === 1
          ? ' accounts for less than 1% of rows, '
          : ' each account for less than 1% of rows, ') +
        count(metrics.rare_rows, 'row') +
        ' in total'
      )
    }
    case 'group_missing': {
      const prefix = field + '缺失率 · ' + group
      if (!field || !group || !text.startsWith(prefix)) return text
      const details =
        /^(?:「([\s\S]*)」|某组)([\d.]+%)（(\d+\/\d+)），其余组 ([\d.]+%)（(\d+\/\d+)）$/.exec(
          text.slice(prefix.length),
        )
      if (!details) return text
      const label = details[1] === undefined ? 'one group' : '“' + details[1] + '”'
      return (
        field +
        ' missing rate · ' +
        group +
        ' ' +
        label +
        ' ' +
        details[2] +
        ' (' +
        details[3] +
        '), other groups ' +
        details[4] +
        ' (' +
        details[5] +
        ')'
      )
    }
    case 'distribution': {
      if (!field || !numbers(metrics.median, metrics.q1, metrics.q3, metrics.flagged)) return text
      const display = (v: number) => Number(v.toPrecision(5)).toString()
      const summary =
        field +
        ' · Median ' +
        display(metrics.median) +
        ', middle 50% from ' +
        display(metrics.q1) +
        ' to ' +
        display(metrics.q3)
      return metrics.flagged
        ? summary +
            '. The IQR rule flagged ' +
            count(metrics.flagged, 'potential outlier') +
            '. None were removed.'
        : summary
    }
    case 'dates': {
      if (!field || !text.startsWith(field)) return text
      const dates = /^ 可解析记录覆盖 (\d{1,4}-\d\d-\d\d) 至 (\d{1,4}-\d\d-\d\d)（UTC）$/.exec(
        text.slice(field.length),
      )
      return dates ? field + ' · Valid dates from ' + dates[1] + ' to ' + dates[2] + ' (UTC)' : text
    }
    default:
      return text
  }
}
