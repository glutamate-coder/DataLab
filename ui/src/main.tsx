import { t, systemText, english, setLanguage, activityLog } from './i18n'
import { useState, useEffect, useRef, useId } from 'react'
import { About, useUpdates } from './About'
import { newRun } from './LayoutStatus'
import { createRoot } from 'react-dom/client'
import {
  AppCtx,
  api,
  filename,
  label as concise,
  running,
  statuses,
  Modal,
  useLab,
  Field,
} from './common'
import {
  Plus,
  FolderOpen,
  FolderPlus,
  ChevronRight,
  ChevronDown,
  Settings,
  PanelLeft,
  PanelRight,
  Loader2,
  Languages,
  BookOpen,
  Clock3,
  TerminalSquare,
  Folder,
  Cpu,
  CheckCircle2,
  RefreshCw,
  Trash2,
  Radio,
  ShieldCheck,
  Table2,
  ListTree,
} from 'lucide-react'
import { Sidebar, DataView, Background, Questions, Assistant } from './workspace'
import { DraftDialogs, DraftStatus, useDrafts } from './Drafts'
import { PathCompare } from './PathCompare'
import { RedrawDialog } from './analysis'
import { PathView } from './PathView'
import { TaskList, PreparingPlan, useExploration, useAIJobs, EnvironmentProgress } from './jobs'
import { ExampleList, CaseRecord } from './Showcase'
import { UsageNotice } from './UsageNotice'
import { GettingStarted } from './GettingStarted'
import 'katex/dist/katex.min.css'
import './style.css'

function Brand() {
  return (
    <div className="brand">
      <svg width="30" height="30" viewBox="0 0 32 32" fill="none">
        <rect width="32" height="32" rx="8.5" fill="var(--brand-fill)" />
        <path
          d="M8 21v-6m8 6V8m8 13V12"
          stroke="white"
          strokeWidth="3.4"
          strokeLinecap="round"
        />
        <circle cx="8" cy="9" r="2.1" fill="var(--soft)" />
      </svg>
      DataLab
    </div>
  )
}
function Cover() {
  const wave = useId()
  return (
    <svg className="cover" viewBox="0 0 455 254" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id={wave} x1="0" y1="0" x2="1" y2=".45">
          <stop stopColor="#acc3d4" />
          <stop offset="1" stopColor="var(--brand-fill)" />
        </linearGradient>
      </defs>
      {Array.from({ length: 31 }, (_, i) => (
        <path
          key={i}
          d={
            'M-10 ' +
            (178 + i * 2.6) +
            ' C100 ' +
            (166 + i * 2.8) +
            ' 101 ' +
            (20 + i * 6.6) +
            ' 202 ' +
            (72 + i * 4.6) +
            ' S350 ' +
            (262 - i * 5.8) +
            ' 500 ' +
            (-52 + i * 3.2)
          }
          stroke={`url(#${wave})`}
          opacity={0.73}
          strokeWidth={1.2}
        />
      ))}
      {[
        [99, 113],
        [199, 72],
        [322, 212],
        [392, 85],
      ].map(([x, y]) => (
        <g key={x}>
          <circle cx={x} cy={y} r="10" fill="var(--brand)" opacity=".2" />
          <circle cx={x} cy={y} r="5" fill="var(--brand)" stroke="white" strokeWidth="2" />
        </g>
      ))}
    </svg>
  )
}
function Home() {
  const { cfg, open, modal, setModal, guideOpen, homeDialog } = useLab()
  const recent = cfg.recent_for_home ?? cfg.recent
  const [name, setName] = useState('')
  return (
    <div className="home">
      <div className="homeInner">
        <div className="hero">
          <Cover />
          <div className="relative">
            <h1>{t('数据科学工作台', 'Data Science Workbench')}</h1>
            <div className="row gap-3 mt-7">
              <button className="primary large" onClick={() => homeDialog('create')}>
                <Plus />
                {t('新建项目', 'New project')}
              </button>
              <button className="outline large" onClick={() => open({})}>
                <FolderOpen />
                {t('打开已有文件夹', 'Open folder')}
              </button>
            </div>
          </div>
        </div>
        <div className="homegrid">
          <div>
            {guideOpen && <GettingStarted />}
            {(!guideOpen || recent.length > 0) && (
              <section>
                <h2 className="row gap-2 mb-5">
                  <Clock3 />
                  {t('最近使用', 'Recent projects')}
                </h2>
                {recent.length === 0 ? (
                  <div className="recentBlank">
                    <Folder size={30} />
                    <strong>{t('还没有最近的项目', 'No recent projects')}</strong>
                  </div>
                ) : (
                  recent.map((s: string) => (
                    <button className="recent" key={s} onClick={() => open({ recent: s })}>
                      <div className="tile">
                        <Folder size={20} />
                      </div>
                      <span className="min-w-0 text-left">
                        <b className="block truncate">{filename(s)}</b>
                        <small className="block truncate">{s}</small>
                      </span>
                      <ChevronRight className="ml-auto shrink-0" />
                    </button>
                  ))
                )}
              </section>
            )}
          </div>
          <ExampleList />
        </div>
        <div className="homeFoot">
          <ShieldCheck size={17} />
          {t(
            '项目保存在本机。调用模型可能产生费用。',
            'Projects are saved locally. Model usage may incur charges.',
          )}
        </div>
      </div>
      {modal === 'create' && (
        <Modal title={t('新建项目', 'New project')} close={() => setModal('')}>
          <Field label={t('项目名称', 'Project name')}>
            <input
              autoFocus
              value={name}
              maxLength={24}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <div className="end">
            <button
              className="primary"
              disabled={!name.trim()}
              onClick={() => open({ name: name.trim().replaceAll(' ', '_') })}
            >
              <FolderPlus />
              {t('选择位置并创建', 'Choose location and create')}
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}
function PromptPreferences({ prompts, update }) {
  const fields = [
    ['common', t('通用偏好', 'Shared preferences')],
    ['explore', t('探索数据', 'Explore data')],
    ['plan', t('生成方案', 'Create plans')],
    ['revise', t('修改方案', 'Revise plans')],
  ]
  return (
    <div className="promptPreferences">
      <p className="muted">
        {t(
          '偏好适用于所有项目，使用时会发给模型。请勿填写密钥或敏感数据。',
          'Preferences apply to all projects and are sent to the model when used. Omit keys and sensitive data.',
        )}
      </p>
      {fields.map(([key, label]) => (
        <label key={key}>
          <strong>{label}</strong>
          <textarea
            aria-label={label}
            rows={2}
            placeholder={
              key === 'common'
                ? t(
                    '适用于下方三项，留空使用默认设置',
                    'Applies to all three tasks below. Leave blank for defaults.',
                  )
                : t('补充要求（可选）', 'Additional instructions (optional)')
            }
            value={prompts?.[key] || ''}
            onChange={(e) => update({ ...prompts, [key]: e.target.value })}
          />
        </label>
      ))}
    </div>
  )
}

function Config() {
  const { p, cfg, setCfg, task, modal, setModal, notify, progress, reload, activities, updates } =
    useLab()
  const [v, set] = useState({ ...cfg, key: '' }),
    [tab, choose] = useState(modal === 'env' ? 'env' : 'model')
  const [inspection, setInspection] = useState<any>()
  const [testing, setTesting] = useState('')
  const target = (address: string) => address.trim().replace(/\/+$/, '')
  const sameAddress = target(v.url) === target(cfg.url)
  const sameModel = v.model === cfg.model && sameAddress && !v.key && !v.clear
  const checkId = useRef(0)
  const inspectionBox = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (inspection && tab === 'model')
      inspectionBox.current?.scrollIntoView({ block: 'nearest' })
  }, [inspection, tab])
  const change = (o) => {
    if ('url' in o || 'key' in o || 'model' in o || 'clear' in o) {
      checkId.current++
      setTesting('')
      setInspection(undefined)
    }
    if ('url' in o && target(o.url) !== target(v.url)) {
      o = {
        ...o,
        key: '',
        clear: false,
        scope: 'summary',
        documents: false,
        document_images: false,
      }
    }
    set({ ...v, ...o })
  }
  useEffect(() => {
    if (!cfg.enabled || tab !== 'model') return
    let active = true
    activities
      .run(
        {
          kind: 'window',
          title: t('读取模型信息', 'Read model details'),
          target: JSON.stringify([cfg.url, cfg.model]),
          transient: true,
        },
        () => api('modelWindow'),
      )
      .then((info) => {
        if (active) set((current) => ({ ...current, ...info }))
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [cfg.enabled, cfg.url, cfg.model, tab])
  async function test(chat = false) {
    const id = ++checkId.current
    setInspection(undefined)
    setTesting(chat ? 'chat' : 'provider')
    try {
      const result = await activities.run(
        {
          kind: chat ? 'ping' : 'provider',
          title: chat ? t('测试对话', 'Test chat') : t('检查接口', 'Check provider'),
          target: crypto.randomUUID(),
          result: (value) => (value.ok ? {} : { status: 'failed', error: value.message }),
        },
        () =>
          chat
            ? api('ping').then(() => ({
                ok: true,
                message: t('对话测试成功。', 'Chat test passed.'),
              }))
            : api('testProvider', { url: v.url, model: v.model, key: v.key, clear: !!v.clear }),
      )
      if (id === checkId.current) setInspection(result)
    } catch (error: any) {
      if (id === checkId.current)
        setInspection({
          ok: false,
          message:
            error.message ||
            t(
              '暂时无法连接，请检查接口和模型名称。',
              'Could not connect. Check the endpoint and model ID.',
            ),
        })
    } finally {
      if (id === checkId.current) setTesting('')
    }
  }
  function save() {
    task(t('保存配置', 'Saving settings'), async () => {
      const updated = await api('saveSettings', v)
      setCfg(updated)
      if (updated.enabled && updated.window_source === 'pending') {
        activities
          .run(
            {
              kind: 'window',
              title: t('读取模型信息', 'Read model details'),
              target: crypto.randomUUID(),
              transient: true,
            },
            () => api('modelWindow'),
          )
          .then((info) => setCfg((prev) => (prev === updated ? { ...prev, ...info } : prev)))
          .catch(() => {})
      }
      set({ ...updated, key: '' })
      notify(t('设置已保存', 'Settings saved'))
      setModal('')
    })
  }
  const info = inspection?.window_source ? inspection : cfg.enabled && sameModel ? v : null
  const actions = (
    <div className="providerActions end">
      <button className="outline" onClick={() => setModal('')}>
        {t('取消', 'Cancel')}
      </button>
      <button className="primary" disabled={!!testing} onClick={save}>
        {t('保存设置', 'Save settings')}
      </button>
    </div>
  )
  return (
    <Modal
      wide={tab !== 'env'}
      title={t('工作台设置', 'Workbench settings')}
      close={() => setModal('')}
    >
      <div className="tabs mb-5 settingsTabs">
        <button className={tab === 'model' ? 'on' : ''} onClick={() => choose('model')}>
          {t('模型与数据', 'Model and data')}
        </button>
        <button className={tab === 'prompts' ? 'on' : ''} onClick={() => choose('prompts')}>
          {t('系统提示词', 'System prompts')}
        </button>
        {p && (
          <button className={tab === 'env' ? 'on' : ''} onClick={() => choose('env')}>
            {t('项目环境', 'Project environment')}
          </button>
        )}
        <button className={tab === 'about' ? 'on' : ''} onClick={() => choose('about')}>
          {t('关于', 'About')}
          {updates.available && <span className="updateDot" aria-hidden="true" />}
        </button>
      </div>
      {tab === 'about' ? (
        <About updates={updates}>
          <Brand />
          <Cover />
        </About>
      ) : tab === 'prompts' ? (
        <>
          <PromptPreferences
            prompts={v.system_prompts}
            update={(system_prompts) => change({ system_prompts })}
          />
          {actions}
        </>
      ) : tab === 'model' ? (
        <>
          <div className="providerGrid">
            <div>
              <label className="checkline">
                <input
                  type="checkbox"
                  checked={v.enabled}
                  onChange={(e) => change({ enabled: e.target.checked })}
                />
                <strong>{t('启用 OpenAI 兼容接口', 'Enable an OpenAI-compatible API')}</strong>
              </label>
              <p className="muted mb-4">
                {t('模型服务商可能收取调用费用。', 'Your provider may charge for model usage.')}
              </p>
              <Field label={t('API 地址', 'API endpoint')}>
                <input
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="https://…/v1"
                  value={v.url}
                  onChange={(e) => change({ url: e.target.value })}
                />
              </Field>
              <Field label={t('模型名称', 'Model ID')}>
                <input
                  spellCheck={false}
                  value={v.model}
                  onChange={(e) => change({ model: e.target.value })}
                  placeholder={t('服务商提供的模型 ID', 'Model ID supplied by your provider')}
                />
              </Field>
              <Field
                label={t('API 密钥', 'API key')}
                hint={
                  sameAddress && cfg.usesEnvKey && !v.key
                    ? t(
                        '正使用 .env 密钥。新密钥将优先使用并存入 Windows 凭据管理器。',
                        'Using the .env key. A new key takes priority and is saved in Windows Credential Manager.',
                      )
                    : t(
                        '按地址保存在 Windows 凭据管理器。输入前请核对地址。',
                        'Stored per endpoint in Windows Credential Manager. Verify the endpoint first.',
                      )
                }
              >
                <input
                  type="password"
                  autoComplete="off"
                  aria-label={t('API 密钥', 'API key')}
                  value={v.key}
                  onChange={(e) => change({ key: e.target.value, clear: false })}
                  placeholder={
                    sameAddress && cfg.hasKey && !v.clear
                      ? t('已配置，留空沿用', 'Leave blank to keep the saved key')
                      : t(
                          '本地接口或已有密钥可留空',
                          'Optional for local services or a saved key',
                        )
                  }
                />
              </Field>
              {sameAddress && cfg.credential_error && (
                <p className="warning mb-3" role="alert">
                  {systemText(cfg.credential_error)}
                </p>
              )}
              {sameAddress && cfg.hasStoredKey && (
                <label className="checkline mb-4">
                  <input
                    type="checkbox"
                    checked={!!v.clear}
                    onChange={(e) => change({ clear: e.target.checked, key: '' })}
                  />
                  {t(
                    '移除此地址的系统凭据，同地址 .env 密钥仍生效',
                    'Remove the saved key. A matching .env key still applies.',
                  )}
                </label>
              )}
              <div className="row gap-2 flex-wrap">
                <button
                  className="outline"
                  disabled={!!testing || !v.url.trim() || !v.model.trim()}
                  onClick={() => test()}
                >
                  {testing === 'provider' ? <Loader2 className="animate-spin" /> : <Radio />}
                  {testing === 'provider'
                    ? t('正在检查…', 'Checking…')
                    : t('检查接口', 'Check endpoint')}
                </button>
                <small>
                  {t(
                    '仅读取模型信息，不发送项目数据。',
                    'Reads model details only. No project data sent.',
                  )}
                </small>
              </div>
              {inspection && (
                <div
                  ref={inspectionBox}
                  role="status"
                  className={
                    inspection.ok && inspection.model_found !== false
                      ? 'callout mt-3'
                      : 'warning mt-3'
                  }
                >
                  {systemText(inspection.message)}
                </div>
              )}
              {cfg.enabled && sameModel && v.enabled && (
                <button
                  disabled={!!testing}
                  className="link text-xs mt-3"
                  onClick={() => test(true)}
                >
                  {testing === 'chat'
                    ? t('正在测试对话…', 'Testing chat…')
                    : t('测试对话（可能计费）', 'Test chat (charges may apply)')}
                </button>
              )}
            </div>
            <div>
              <h3>{t('数据发送范围', 'Data sharing')}</h3>
              {!sameAddress &&
                (cfg.hasKey || cfg.documents || cfg.enabled || cfg.scope !== 'summary') && (
                  <p className="callout mb-4">
                    {t(
                      '地址已更改，临时密钥和共享权限已重置。',
                      'Endpoint changed. Unsaved key and sharing permissions reset.',
                    )}
                  </p>
                )}
              <section className="providerLimit">
                <b>
                  {t(
                    '默认仅发结构和统计摘要',
                    'Default data sharing · Structure and summaries',
                  )}
                </b>
                <p>
                  {t(
                    '数据在本机处理。问题、背景、字段说明和结果也可能发送。',
                    'Data is processed locally. Questions, context, field definitions and results may also be shared.',
                  )}
                </p>
                <p>
                  {t(
                    '「预览模型输入」可选每表最多 8 行样例，仅限首次方案请求。',
                    'Preview model input lets you share up to 8 rows per table for the first plan request only.',
                  )}
                </p>
              </section>
              <label className="checkline">
                <input
                  type="checkbox"
                  checked={v.documents}
                  onChange={(e) =>
                    change({ documents: e.target.checked, document_images: false })
                  }
                />
                {t(
                  '按需共享资料文件名和相关文字',
                  'Share document names and relevant text as needed',
                )}
              </label>
              {v.documents && (
                <label className="checkline">
                  <input
                    type="checkbox"
                    checked={!!v.document_images}
                    onChange={(e) => change({ document_images: e.target.checked })}
                  />
                  {t(
                    '允许按需发送相关页的内嵌图片（需支持读图的模型）',
                    'Include embedded images on relevant pages (requires vision support)',
                  )}
                </label>
              )}
              <div className="providerWindow" role="status">
                <b>{t('上下文容量', 'Context window')}</b>
                <span>
                  {!info
                    ? t('检查接口后自动读取', 'Detected on endpoint check')
                    : ['provider', 'estimate'].includes(info.window_source)
                      ? info.context_window.toLocaleString('en-US') +
                        ' tokens' +
                        (info.window_source === 'estimate' ? t('（估算）', ' (estimated)') : '')
                      : t('正在自动读取…', 'Checking provider limit…')}
                </span>
              </div>
            </div>
          </div>
          {actions}
        </>
      ) : (
        <>
          <h3>{t('Python 3.12 · 项目共享环境', 'Python 3.12 · Shared project environment')}</h3>
          <p className="muted mt-2">
            {t(
              '本项目的分析共用已安装的包。脚本可以并行运行，更新依赖要等正在运行的脚本结束。',
              'Analyses in this project share installed packages. Scripts can run in parallel. Package updates wait for running scripts to finish.',
            )}
          </p>
          <EnvironmentProgress progress={progress} project={p} />
          {progress.error && (
            <p className="warning" role="alert">
              {systemText(progress.error)}
            </p>
          )}
          <div className="row gap-2 my-4">
            <button
              className="outline"
              onClick={() =>
                task(t('修复环境', 'Repair environment'), async () => {
                  await api('repair')
                  await reload()
                  notify(t('修复完成', 'Environment repaired'))
                })
              }
            >
              <RefreshCw />
              {t('修复环境', 'Repair environment')}
            </button>
            <button
              className="outline"
              onClick={() =>
                task(t('清空缓存', 'Clearing cache'), async () =>
                  notify(
                    t('已清除预览及 ', 'Cleared previews and ') +
                      (await api('clearCache')) +
                      t(' 个字节码缓存', ' bytecode files'),
                  ),
                )
              }
            >
              <Trash2 />
              {t('清理缓存', 'Clear cache')}
            </button>
          </div>
          <div className="row gap-2 my-4">
            <label>
              {t('中间表缓存 ·', 'Intermediate table cache ·')}{' '}
              {(p.cache_bytes / 1048576).toFixed(1)} MiB
              <select
                className="compact"
                value={p.paths.cache_budget / 1048576}
                onChange={(e) => {
                  const budget = Number(e.target.value) * 1048576
                  task(t('调整缓存', 'Updating cache'), async () => {
                    await api('clearStepCache', { budget })
                    await reload()
                  })
                }}
              >
                {[0, 128, 512, 1024, 4096].map((m) => (
                  <option key={m} value={m}>
                    {m ? m + ' MiB' : t('禁用', 'Off')}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="outline"
              onClick={() =>
                task(t('清除中间表缓存', 'Clearing intermediate tables'), async () => {
                  await api('clearStepCache')
                  await reload()
                })
              }
            >
              {t('清除临时表', 'Clear temporary tables')}
            </button>
          </div>
          <small>
            {t(
              '清理后可能需要复算。手动保存的项目数据和报告会保留。',
              'Cleared tables may need to be recomputed. Saved datasets and reports are kept.',
            )}
          </small>
          {!!Object.keys(p.packages).length && (
            <details className="mt-4">
              <summary>
                {t('依赖版本', 'Package versions')} · {Object.keys(p.packages).length}
              </summary>
              {Object.entries(p.packages).map(([k, x]) => (
                <div key={k} className="kv">
                  {k}
                  <code>{String(x)}</code>
                </div>
              ))}
            </details>
          )}
        </>
      )}
    </Modal>
  )
}
const tabs = () =>
  [
    ['plan', t('分析流程', 'Analysis'), ListTree],
    ['data', t('数据', 'Data'), Table2],
  ] as const

// A small window has one side panel at a time. Keep the wide layout and
// user-chosen widths intact while temporarily making room for the analysis.
function usePanels() {
  const [viewport, resize] = useState(window.innerWidth)
  const [widths, setWidths] = useState({ left: 255, right: 0 })
  const [wide, setWide] = useState({ left: true, right: true })
  const [narrow, setNarrow] = useState({ left: true, right: false })
  const compact = viewport < 1100
  const visible = compact ? narrow : wide
  const room = Math.max(255, viewport - 500)
  const showLeft = visible.left && !(compact && visible.right)
  const left = showLeft ? Math.min(widths.left, room - (visible.right ? 255 : 0)) : 0
  const right = visible.right
    ? Math.min(widths.right || (viewport < 1250 ? 300 : 338), room - left)
    : 0

  useEffect(() => {
    const update = () => resize(window.innerWidth)
    window.addEventListener('resize', update)
    return () => window.removeEventListener('resize', update)
  }, [])

  const show = (side: 'left' | 'right', open = true) => {
    if (compact && side === 'left' && open) setNarrow({ left: true, right: false })
    else (compact ? setNarrow : setWide)((prev) => ({ ...prev, [side]: open }))
  }
  const drag = (ev, side: 'left' | 'right') => {
    ev.preventDefault()
    const move = (e) => {
      const available = room - (side === 'left' ? right : left)
      const width =
        side === 'left'
          ? Math.min(available, 390, Math.max(196, e.clientX))
          : Math.min(available, 520, Math.max(255, viewport - e.clientX))
      setWidths((prev) => ({ ...prev, [side]: width }))
    }
    const end = () => {
      document.removeEventListener('pointermove', move)
      document.removeEventListener('pointerup', end)
      document.removeEventListener('pointercancel', end)
    }
    document.addEventListener('pointermove', move)
    document.addEventListener('pointerup', end)
    document.addEventListener('pointercancel', end)
  }
  return { left, right, show, drag }
}

function Startup() {
  const [startup, setStartup] = useState<any>()
  const [connection, reconnect] = useState(0)
  const [bootError, setBootError] = useState('')
  useEffect(() => {
    let active = true
    let loading = false
    setBootError('')
    const timeout = window.setTimeout(() => {
      if (active)
        setBootError(
          t(
            '桌面工作台尚未就绪。请稍候，或重新连接。',
            'The desktop app is not ready. Wait a moment or reconnect.',
          ),
        )
    }, 15000)
    async function boot() {
      // WebView2 publishes an empty api object before binding the Python methods.
      if (loading || typeof window.pywebview?.api?.call !== 'function') return
      loading = true
      try {
        const response = await api('startup')
        if (active) setStartup(response)
      } catch (e: any) {
        if (active)
          setBootError(e.message || t('未能读取本地设置。', 'Could not read local settings.'))
      } finally {
        window.clearTimeout(timeout)
      }
    }
    window.addEventListener('pywebviewready', boot)
    void boot()
    return () => {
      active = false
      window.clearTimeout(timeout)
      window.removeEventListener('pywebviewready', boot)
    }
  }, [connection])
  if (startup?.notice)
    return (
      <UsageNotice
        revision={startup.notice}
        language={startup.language}
        onAccept={() => {
          setStartup(undefined)
          reconnect((v) => v + 1)
        }}
      >
        <Brand />
      </UsageNotice>
    )
  if (startup?.settings) return <App initial={startup.settings} />
  return (
    <div className="shell">
      <div className="center" role="status">
        {bootError ? (
          <div className="text-center max-w-md p-5">
            <p className="mb-4">{systemText(bootError)}</p>
            <button className="outline" onClick={() => reconnect((v) => v + 1)}>
              {t('重新连接工作台', 'Reconnect')}
            </button>
          </div>
        ) : (
          <>
            <Loader2 className="animate-spin" />
            {t('正在连接桌面工作台…', 'Connecting to the desktop app…')}
          </>
        )}
      </div>
    </div>
  )
}

function App({ initial }) {
  const [cfg, setCfg] = useState(initial),
    [p, setP] = useState<any>(null),
    [view, setView] = useState('start'),
    [modal, setModal] = useState('')
  const [id, setId] = useState(''),
    [file, setFile] = useState<any>(),
    [compare, setCompare] = useState<any[]>([])
  const [progress, setProgress] = useState<any>({ jobs: [], finished: [] }),
    [busy, setBusy] = useState(''),
    [toast, setToast] = useState(''),
    [error, setError] = useState('')
  const [switching, setSwitching] = useState(false)
  const [guideOpen, setGuideOpen] = useState(initial.onboarding_seen === false)
  const updates = useUpdates(!!cfg)
  setLanguage(cfg?.language)
  const switchLanguage = async () => {
    if (!cfg || switching) return
    setSwitching(true)
    try {
      const { language } = await api('setLanguage', { language: english() ? 'zh' : 'en' })
      setCfg((prior) => ({ ...prior, language }))
    } catch (error: any) {
      setError(error.message)
    } finally {
      setSwitching(false)
    }
  }
  const { left, right, show, drag } = usePanels()
  const [key, refresh] = useState(0)
  const timer = useRef<any>(null)
  const n = p?.nodes.find((x) => x.id === id)
  const drafts = useDrafts(p, n)
  const notify = (t: string) => {
    setToast(t)
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setToast(''), 3600)
  }
  const finishGuide = async () => {
    if (!guideOpen) return
    if (cfg?.onboarding_seen === false) {
      try {
        await api('finishOnboarding')
        setCfg((prev) => ({ ...prev, onboarding_seen: true }))
      } catch {
        notify(
          t(
            '未能保存新手指导状态，下次启动时可能再次显示。',
            'Could not save this preference. The guide may appear again next time.',
          ),
        )
      }
    }
    setGuideOpen(false)
  }
  const homeDialog = async (name: 'create' | 'settings') => {
    await finishGuide()
    setModal(name)
  }
  const exploration = useExploration(p, cfg, progress, notify)
  const [redraw, setRedraw] = useState<any>()
  const activities = useAIJobs(p, cfg, drafts, notify)
  const drawing = activities.entries.find(
    (j) => j.kind === 'redraw' && j.status === 'running' && j.root === p?.root && j.id === id,
  )
  const task = async (label, fn) => {
    setBusy(label)
    try {
      return await fn()
    } catch (e: any) {
      setError(e.message || String(e))
    } finally {
      setBusy('')
    }
  }
  useEffect(() => {
    if (!cfg) return
    let active = true
    let next: number
    const poll = async () => {
      let wait = 1800
      try {
        const v = await window.pywebview.api.pulse()
        if (!active) return
        setProgress((prev) => (JSON.stringify(prev) === JSON.stringify(v) ? prev : v))
        if (v.jobs.length || v.preparations?.length || v.env === 'loading') wait = 450
        const ended = p?.nodes.filter(
          (x) => running(x) && !v.jobs.some((j) => j.root === p.root && j.id === x.id),
        )
        if (
          p &&
          v.jobs.some((j) => j.project_instance === p.instance && j.revision > p.paths.revision)
        ) {
          const next = await api('state')
          if (active)
            setP((prev) =>
              prev?.instance === next.instance && prev.paths.revision < next.paths.revision
                ? next
                : prev,
            )
        }
        if (ended?.length) {
          const state = await api('state')
          if (!active || state.root !== p.root) return
          const updated = state.nodes.filter(
            (x) => ended.some((y) => x.id === y.id) && !running(x),
          )
          if (!updated.length) return
          setP((prev) => (prev?.instance === state.instance ? state : prev))
          if (updated.length !== 1 || updated[0].id !== id || view !== 'running')
            notify(
              updated.length > 2
                ? updated.length +
                    t(' 项任务已结束，请查看任务记录', ' tasks finished. See the activity log.')
                : updated
                    .map(
                      (x) =>
                        state.question_numbers[x.qid] +
                        ' · ' +
                        x.plan.name +
                        ' ' +
                        statuses[x.status],
                    )
                    .join('，'),
            )
        }
      } catch {
      } finally {
        if (active) next = window.setTimeout(poll, wait)
      }
    }
    poll()
    return () => {
      active = false
      clearTimeout(next)
    }
  }, [cfg, p?.root, p?.nodes, id, view, exploration.task_id])
  useEffect(() => {
    if (view === 'running' && n && !running(n)) setView('plan')
  }, [view, n?.id, n?.status])
  useEffect(() => {
    const k = (e) => {
      if (e.key === 'Escape') {
        setError('')
        setModal('')
      }
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [])
  useEffect(() => {
    if (progress.env === 'ready' && p && !Object.keys(p.packages).length)
      api('state')
        .then((state) =>
          setP((prev) =>
            prev?.root === state.root ? { ...prev, packages: state.packages } : prev,
          ),
        )
        .catch(() => {})
  }, [progress.env, p?.root])
  const reload = async () => {
    const state = await api('state')
    setP(state)
    return state
  }
  const seq = useRef(0)
  const selectPath = async (at) => {
    const request = ++seq.current
    try {
      const state = await api('selectPath', { at, instance: p.instance })
      if (request !== seq.current) return
      setP(state)
      focus(
        state.nodes.find((x) => x.id === at.run_id),
        'plan',
        true,
      )
    } catch (e: any) {
      setError(e.message)
    }
  }
  const focus = (node, v = '', restore = false) => {
    const request = ++seq.current
    setId(node.id)
    setView(v || (running(node) ? 'running' : 'plan'))
    setFile(node.inputs[0])
    if (!restore)
      api('focus', { id: node.id })
        .then((state) => {
          if (request === seq.current)
            setP((prev) => (prev?.instance === state.instance ? state : prev))
        })
        .catch((e) => setError(e.message))
  }
  const overview = () => {
    ++seq.current
    setId('')
    setView('start')
    refresh((k) => k + 1)
  }
  const start = overview
  const open = (a) =>
    task(t('打开本地项目', 'Opening project'), async () => {
      await finishGuide()
      await drafts.files.flush()
      const state = await api('open', a)
      if (!state) return
      const notice = await drafts.files.load(state)
      if (notice) notify(notice)
      setP(state)
      setModal('')
      setCompare([])
      setFile(state.selected[0] || state.files[0])
      setCfg(await api('settings'))
      const current = state.nodes.find((x) => x.id === state.current)
      if (current) focus(current, state.slice?.terminal ? '' : 'plan', true)
      else start()
      return state
    })
  const draft = (args) =>
    !cfg.enabled
      ? setModal('settings')
      : task(t('提交问题', 'Submitting question'), async () => {
          const d = await api('design', args)
          if (args.resume && args.token) drafts.saveClarification(null)
          if (!args.parent && !args.exploration_id && args.question === drafts.ask)
            drafts.setAsk('')
          const state = await reload()
          focus(state.nodes.find((x) => x.id === d.id))
          setModal('')
          return true
        })
  const run = (node, plan) =>
    task(t('提交后台任务', 'Starting background task'), async () => {
      const edited = !node.folder
        ? await api('edit', {
            node_id: node.id,
            plan,
            status: 'pending',
            revision: node.revision,
          })
        : null
      const result = await api('run', {
        id: node.id,
        revision: edited?.revision,
        approved: plan.packages.map((x) => x.name),
      })
      if (cfg.enabled) newRun(p.instance, result.id)
      const state = await reload()
      focus(
        state.nodes.find((x) => x.id === result.id),
        'running',
      )
      setModal('')
    })
  const cancelRun = async (id: string) => {
    try {
      if (await window.pywebview.api.cancel(id)) notify(t('正在取消这次运行', 'Cancelling run'))
    } catch (e: any) {
      setError(e.message)
    }
  }
  const mention = (s, at = undefined) => {
    drafts.setQuote({ text: s, at })
    if (!right) show('right')
  }
  const previous = useRef({ view: 'plan', scroll: 0 })
  const openComparison = () => {
    if (view === 'compare') return
    previous.current = { view, scroll: document.querySelector('.mainbody')?.scrollTop || 0 }
    setView('compare')
  }
  const closeComparison = () => {
    setView(previous.current.view)
    requestAnimationFrame(() =>
      document.querySelector('.mainbody')?.scrollTo(0, previous.current.scroll),
    )
  }
  const applyHistory = (state) => {
    if (p.instance !== state.instance) return
    ++seq.current
    setP(state)
    const ids = new Set(state.nodes.map((x) => x.id))
    const retained = compare.filter((at) => ids.has(at.run_id))
    setCompare(retained)
    if (id && !ids.has(id)) {
      const next = state.nodes.find((x) => x.id === state.current)
      if (view === 'background' || view === 'data') {
        setId(next?.id || '')
      } else if (next) focus(next, 'plan', true)
      else start()
    } else if (view === 'compare' && retained.length < 2) closeComparison()
  }
  const state = {
    updates,
    applyHistory,
    openComparison,
    closeComparison,
    p,
    setP,
    cfg,
    setCfg,
    n,
    task,
    notify,
    setError,
    modal,
    setModal,
    view,
    setView,
    focus,
    selectPath,
    open,
    guideOpen,
    finishGuide,
    homeDialog,
    reload,
    progress,
    cancelRun,
    exploration,
    editChart: (target, restoredRun = '') =>
      cfg.enabled || restoredRun
        ? setRedraw({ ...target, id: restoredRun || id, instance: p.instance })
        : setModal('settings'),
    drawing,
    activities,
    overview,
    start,
    run,
    draft,
    file,
    setFile,
    mention,
    revealAssistant: () => show('right'),
    ...drafts,
    compare,
    setCompare,
  }
  useEffect(() => {
    if (modal === 'import' && !left) show('left')
  }, [modal, left])
  const env =
    progress.env === 'ready'
      ? t('环境就绪', 'Ready')
      : progress.env === 'failed'
        ? t('环境异常', 'Setup failed')
        : progress.env === 'idle'
          ? t('按需准备', 'On demand')
          : t('准备环境', 'Setting up')
  return (
    <AppCtx.Provider value={state}>
      <div className="shell">
        <header>
          <button
            onClick={() => {
              setP(null)
              setModal('')
            }}
          >
            <Brand />
          </button>
          {p && (
            <>
              <span className="divider" />
              <button
                title={t('返回项目首页', 'Back to home')}
                className="projectName"
                onClick={() => setP(null)}
              >
                <FolderOpen size={16} />
                <span className="truncate">{p.name}</span>
                <ChevronDown size={14} />
              </button>
              <button
                title={
                  left
                    ? t('折叠项目导航', 'Hide navigation')
                    : t('展开项目导航', 'Show navigation')
                }
                aria-expanded={!!left}
                className={left ? 'icon' : 'icon openPanel'}
                onClick={() => show('left', !left)}
              >
                <PanelLeft />
                {!left && <span>{t('项目导航', 'Navigation')}</span>}
              </button>
            </>
          )}
          <div className="grow" />
          {cfg && !p && !guideOpen && (
            <button
              className="link mr-3"
              onClick={() => {
                setGuideOpen(true)
                document.querySelector('.home')?.scrollTo(0, 0)
              }}
            >
              <BookOpen />
              {t('新手指导', 'Getting started')}
            </button>
          )}
          {p?.showcase && (
            <button className="link mr-3" onClick={() => setModal('caseRecord')}>
              {t('实测记录', 'Case notes')}
            </button>
          )}
          <TaskList />
          {cfg && (
            <button
              className="languageToggle"
              title={t('Switch to English', '切换为中文')}
              aria-label={t('Switch to English', '切换为中文')}
              onClick={switchLanguage}
              disabled={switching}
            >
              <Languages size={16} />
              {english() ? '中文' : 'EN'}
            </button>
          )}
          {p && (
            <button
              title={t('项目环境', 'Project environment')}
              className="env"
              onClick={() => {
                reload()
                setModal('env')
              }}
            >
              <span className={'greenDot ' + progress.env} />
              {env}
            </button>
          )}
          {cfg && (
            <button
              className="model"
              title={t('配置模型', 'Set up model')}
              onClick={() => homeDialog('settings')}
            >
              <Cpu size={16} />
              <span className="truncate">
                {cfg.enabled
                  ? cfg.model
                  : cfg.hasKey
                    ? t('启用已配置的模型', 'Enable saved model')
                    : t('配置模型', 'Set up model')}
              </span>
              <ChevronDown size={14} />
            </button>
          )}
          <button
            className="icon settingsButton"
            title={t('设置', 'Settings')}
            aria-description={updates.available ? t('有新版本，打开关于查看', 'Update available in About') : undefined}
            onClick={() => homeDialog('settings')}
          >
            <Settings />
            {updates.available && (
              <span className="updateDot" aria-hidden="true" title={t('有新版本 ', 'Update available · ') + updates.release.latest} />
            )}
          </button>
          {p && (
            <button
              className={right ? 'icon' : 'icon openPanel'}
              title={right ? t('折叠助手', 'Hide assistant') : t('展开助手', 'Show assistant')}
              aria-expanded={!!right}
              onClick={() => show('right', !right)}
            >
              <PanelRight />
              {!right && <span>{t('AI 助手', 'AI assistant')}</span>}
            </button>
          )}
        </header>
        {!p ? (
          <Home />
        ) : (
          <>
            {modal === 'caseRecord' && p.showcase && <CaseRecord />}
            {redraw && redraw.instance === p.instance && redraw.id === id && (
              <RedrawDialog target={redraw} close={() => setRedraw(undefined)} />
            )}
            <div className="flex flex-1 min-h-0 relative">
              <aside style={{ width: left, display: left ? 'block' : 'none' }}>
                <Sidebar />
                <div className="drag left" onPointerDown={(e) => drag(e, 'left')} />
              </aside>
              <main>
                {n && ['running', 'plan', 'data'].includes(view) && (
                  <div className="nodeHead">
                    <div className="row gap-2">
                      <span className="qid" title={t('固定 ID ', 'Internal ID ') + n.qid}>
                        {p.question_numbers[n.qid]}
                      </span>
                      <h2 title={n.question} className="truncate">
                        {concise(p.tree.find((q) => q.id === n.qid)?.title || n.question, 32)}
                      </h2>
                    </div>
                    <div className="tabs">
                      {tabs().map(([v, label, Icon]) => (
                        <button
                          className={(view === 'running' ? 'plan' : view) === v ? 'on' : ''}
                          key={v}
                          onClick={() => setView(v === 'plan' && running(n) ? 'running' : v)}
                        >
                          <Icon />
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                <div
                  className="mainbody"
                  key={
                    id + key + (view === 'running' ? 'plan' : view) + (p.slice?.at.op_id || '')
                  }
                >
                  {view === 'start' && <Questions />}
                  {view === 'data' && <DataView />}
                  {view === 'background' && <Background />}
                  {n &&
                    (view === 'plan' || view === 'running') &&
                    (n.incomplete ? <PreparingPlan /> : <PathView key={n.revision} />)}
                  {view === 'compare' && <PathCompare key={JSON.stringify(compare)} />}
                </div>
              </main>
              {right > 0 && (
                <aside className="right" style={{ width: right }}>
                  <div className="drag rightdrag" onPointerDown={(e) => drag(e, 'right')} />
                  <Assistant />
                </aside>
              )}
            </div>
            <footer>
              <span>
                <CheckCircle2 />{' '}
                {systemText(p.readonly || p.warning) || t('已保存项目记录', 'Project saved')}
              </span>
              <DraftStatus />
              <button title={p.root} onClick={() => api('folder')}>
                <Folder />
                {t('本地项目', 'Local project')}
              </button>
              <span className="grow" />
              <button onClick={() => setModal('logs')}>
                <TerminalSquare />
                {t('运行记录', 'Activity log')}
              </button>
            </footer>
          </>
        )}
        <DraftDialogs />
        {['settings', 'env'].includes(modal) && cfg && <Config />}
        {modal === 'logs' && (
          <Modal title={t('运行记录', 'Activity log')} close={() => setModal('')}>
            <pre>
              {activityLog(progress.jobs.find((j) => j.id === id)?.log || n?.log || [], n) ||
                t('暂时没有运行记录', 'No activity yet')}
            </pre>
          </Modal>
        )}
        {busy && (
          <div className="overlay high">
            <div className="modal runModal">
              <Loader2 className="animate-spin accent" />
              <h2>{systemText(busy)}</h2>
            </div>
          </div>
        )}
        {toast && (
          <div className="toast">
            <CheckCircle2 />
            {systemText(toast)}
          </div>
        )}
        {error && (
          <div className="error">
            <Modal title={t('操作未完成', 'Action incomplete')} close={() => setError('')}>
              <pre>{systemText(error)}</pre>
              <div className="end mt-4">
                <button className="primary" onClick={() => setError('')}>
                  {t('知道了', 'OK')}
                </button>
              </div>
            </Modal>
          </div>
        )}
      </div>
    </AppCtx.Provider>
  )
}
createRoot(document.getElementById('root')!).render(<Startup />)
