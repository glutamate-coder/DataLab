import { t, english, systemText } from './i18n'
import { useState, useEffect, useRef } from 'react'
import { ChatProgress, ExplorationRecord } from './Exploration'
import {
  Plus,
  ChevronRight,
  ChartNoAxesCombined,
  Check,
  CheckCircle,
  FilePlus2,
  Database,
  GitCompare,
  GitBranch,
  RefreshCw,
  Star,
  ArrowUp,
  Lightbulb,
  Loader2,
  Sparkles,
  X,
  SquarePen,
  ArrowRight,
  BookOpen,
  Boxes,
  Paperclip,
} from 'lucide-react'
import {
  useLab,
  format,
  scopeLabel,
  attemptedScope,
  filename,
  api,
  Empty,
  Grid,
  Field,
  Fold,
  Modal,
  Md,
  statuses,
  label as concise,
  size,
} from './common'
import { SaveDataset } from './SaveDataset'
import { DataPreview, FileIcon } from './DataPreview'
import { HistoryTree } from './HistoryTree'
import { InputReview } from './InputReview'
import { RecycleBin } from './HistoryActions'
import { ProjectFacts } from './ProjectFacts'

export function Sidebar() {
  const {
    p,
    n,
    task,
    setP,
    setView,
    view,
    setFile,
    file,
    focus,
    selectPath,
    openComparison,
    start,
    overview,
    compare,
    setCompare,
    modal,
    setModal,
  } = useLab()
  function toggle(f) {
    const on = p.selected.find((v) => v.path === f.path)
    const items = on
      ? p.selected.filter((v) => v.path !== f.path)
      : [...p.selected, { path: f.path, key: '' }]
    task(t('更新数据', 'Updating inputs'), async () => setP(await api('select', { items })))
  }
  return (
    <div className="sidePane">
      <button className="newQuestion" onClick={start}>
        <Plus />
        {t('新建分析问题', 'New question')}
      </button>
      <div className="projectNav">
        <button className={'nav ' + (view === 'start' ? 'active' : '')} onClick={overview}>
          <Boxes />
          {t('项目概览', 'Project overview')}
        </button>
        <button
          className={'nav ' + (view === 'background' ? 'active' : '')}
          onClick={() => setView('background')}
        >
          <BookOpen />
          {t('项目背景', 'Project background')}
          {!!p.background.length && <CheckCircle className="ml-auto accent" />}
        </button>
      </div>
      <div className="sidebarScroll">
        <Fold
          name={t('数据与资料 · ', 'Files · ') + p.files.length}
          action={
            <div className="row">
              <button
                className="mini"
                title={t('刷新文件', 'Refresh files')}
                onClick={() =>
                  task(t('刷新文件', 'Refresh files'), async () => setP(await api('refresh')))
                }
              >
                <RefreshCw />
              </button>
              <button
                className="mini"
                title={t('导入文件', 'Import files')}
                onClick={() => setModal('import')}
              >
                <Plus />
              </button>
            </div>
          }
        >
          <div className="files">
            {p.files.map((f) => (
              <div
                key={f.path}
                className={
                  'nav file ' + (view === 'data' && file?.path === f.path ? 'active' : '')
                }
              >
                <input
                  type="checkbox"
                  title={t('参与分析', 'Include in analysis')}
                  checked={!!p.selected.find((x) => x.path === f.path)}
                  onChange={() => toggle(f)}
                />
                <button
                  className="row gap-2 flex-1 min-w-0"
                  title={f.path}
                  onClick={() => {
                    setFile(p.selected.find((x) => x.path === f.path) || f)
                    setView('data')
                  }}
                >
                  <FileIcon kind={f.kind} />
                  <span className="truncate">{filename(f.path)}</span>
                  {f.changed && <i className="changed">{t('已变更', 'Changed')}</i>}
                </button>
                {p.paths.saved[f.path] &&
                  p.nodes.some((v) => v.id === p.paths.saved[f.path].ref.run_id) && (
                    <button
                      title={t('回到来源步骤', 'Go to source step')}
                      className="mini"
                      onClick={() => selectPath(p.paths.saved[f.path].ref)}
                    >
                      <GitBranch />
                    </button>
                  )}
              </div>
            ))}
          </div>
          {!p.files.length && (
            <button className="nav muted" onClick={() => setModal('import')}>
              {t('＋ 添加本地文件', '＋ Add local files')}
            </button>
          )}
        </Fold>
        <Fold
          name={t('分析历史', 'Analysis history')}
          action={
            <div className="row">
              <RecycleBin key={p.instance} />
              <button title={t('新问题', 'New question')} className="mini" onClick={start}>
                <Plus />
              </button>
            </div>
          }
        >
          {!p.nodes.length && (
            <p className="muted text-center py-4 text-xs">
              {t('创建方案后在这里回看', 'Your plans will appear here')}
            </p>
          )}
          <HistoryTree key={p.instance} />
        </Fold>
      </div>
      <button
        className="outline compareButton"
        title={t('选择两个或更多步骤', 'Select at least two steps')}
        disabled={compare.length < 2}
        onClick={openComparison}
      >
        <GitCompare />
        {t('比较分支', 'Compare branches')}{' '}
        <small>
          {compare.length} {t('已选', 'selected')}
        </small>
      </button>
      {modal === 'import' && (
        <Modal title={t('添加本地文件', 'Add local files')} close={() => setModal('')}>
          <p>
            {t(
              '文件会复制到项目，重名时自动编号。原件保留。',
              'Files are copied into the project. Duplicates are numbered and originals are kept.',
            )}
          </p>
          <div className="end mt-5">
            <button
              className="primary"
              onClick={() =>
                task(t('导入数据', 'Importing data'), async () => {
                  setP(await api('import'))
                  setModal('')
                })
              }
            >
              <FilePlus2 />
              {t('选择并复制', 'Select and copy')}
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}

export function DataView() {
  const { p, file, setFile, task, setP, mention, setError, notify } = useLab()
  const [d, D] = useState<any>(),
    [slice, setSlice] = useState<{ file: any; indices: number[] }>(),
    [col, C] = useState(''),
    [offset, O] = useState(0),
    [meaning, M] = useState('')
  const selected = file || p.selected[0] || p.files[0],
    path = selected?.path,
    item = p.files.find((f) => f.path === path) || selected,
    indices = slice?.file === selected ? slice?.indices : undefined
  useEffect(() => {
    O(0)
    C('')
  }, [path, selected?.key])
  useEffect(() => {
    let active = true
    if (!path) return
    D(null)
    api('inspect', { file: selected, offset, indices })
      .then((v) => {
        if (active) D(v)
      })
      .catch((e) => {
        if (active) {
          D({ error: e.message })
          setError(e.message)
        }
      })
    return () => {
      active = false
    }
  }, [path, selected?.key, offset, indices, item?.mtime])
  useEffect(() => M(p.dictionary[col] || ''), [col])
  const c = d?.columns?.find((x) => x.name === col)
  const setKey = (key) => {
    setFile({ path, key })
    if (p.selected.some((v) => v.path === path))
      task(t('更新数据集', 'Updating dataset'), async () =>
        setP(
          await api('select', {
            items: p.selected.map((v) => (v.path === path ? { path, key } : v)),
          }),
        ),
      )
  }
  if (!p.files.length) return <Empty>{t('请先添加本地数据', 'Add local data first')}</Empty>
  return (
    <div className="page">
      <div className="row spread gap-2 mb-4">
        <h2 className="row gap-2">
          <Database />
          {t('原始数据预览', 'Source data preview')}
        </h2>
        <select
          className="shrinkSelect"
          aria-label={t('预览文件', 'Preview file')}
          value={path}
          onChange={(e) =>
            setFile(
              p.selected.find((x) => x.path === e.target.value) || { path: e.target.value },
            )
          }
        >
          {p.files.map((f) => (
            <option key={f.path}>{f.path}</option>
          ))}
        </select>
      </div>
      {d?.members?.[0] && (
        <Field
          label={
            item?.kind === '数组'
              ? t('所选变量或数据集', 'Selected variable or dataset')
              : t('工作表或数据集', 'Sheet or dataset')
          }
        >
          <select value={d.key} onChange={(e) => setKey(e.target.value)}>
            {d.members.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </Field>
      )}
      {!d ? (
        <Empty>{t('正在读取文件…', 'Reading file…')}</Empty>
      ) : d.error ? (
        <div className="warning">{systemText(d.error)}</div>
      ) : (
        <>
          <div className="row spread gap-2 mb-4">
            <span className="muted">
              {p.selected.some((v) => v.path === path && (v.key === d.key || !v.key))
                ? t('已选为分析输入', 'Selected for analysis')
                : t('仅预览，尚未参与分析', 'Preview only · Excluded from analysis')}
            </span>
            <button
              className="link"
              onClick={() =>
                task(t('设为唯一输入', 'Updating inputs'), async () => {
                  setP(await api('select', { items: [{ path, key: d.key }] }))
                  notify(
                    t(
                      '已设为唯一输入，点击新建分析问题继续',
                      'Only this dataset is selected. Click New question to continue.',
                    ),
                  )
                })
              }
            >
              {t('只分析这份数据', 'Use only this dataset')}
            </button>
          </div>
          <DataPreview
            data={d}
            file={item}
            setIndices={(indices) => setSlice({ file: selected, indices })}
          />
          {!d.preview && (
            <>
              <div className="row spread mb-3 gap-2 flex-wrap">
                <h3>
                  {item?.kind === '网络'
                    ? t('边列表', 'Edge list')
                    : item?.kind === '空间'
                      ? t('空间要素', 'Spatial features')
                      : t('原始记录', 'Source records')}
                </h3>
                <small>
                  {t(
                    '点击字段名查看分布 · 排序作用于当前页',
                    'Select a field to view its distribution. Sorting applies to this page.',
                  )}
                </small>
              </div>
              <Grid data={d.sample} choose={C} focus={col} max={390} />
              <div className="row spread my-3">
                <small>
                  {d.rows ? d.offset + 1 : 0} – {Math.min(d.rows, d.offset + 100)} /{' '}
                  {format(d.rows)}
                </small>
                <div className="row gap-3">
                  <button
                    className="link"
                    disabled={offset === 0}
                    onClick={() => O(offset - 100)}
                  >
                    {t('上一页', 'Previous')}
                  </button>
                  <button
                    className="link"
                    disabled={offset + 100 >= d.rows}
                    onClick={() => O(offset + 100)}
                  >
                    {t('下一页', 'Next')}
                  </button>
                </div>
              </div>
              {c && (
                <section className="panel">
                  <div className="row spread">
                    <h3>
                      {c.name} <small>{systemText(c.type)}</small>
                    </h3>
                    <button
                      className="link"
                      onClick={() => mention(t('字段 ', 'Field ') + path + ' / ' + col)}
                    >
                      {t('引用字段', 'Quote field')}
                    </button>
                  </div>
                  <p className="muted my-3">
                    {t('唯一值', 'Unique')} {c.unique}　 {t('缺失', 'Missing')} {c.missing}　
                    {c.mean != null
                      ? t('均值 ', 'Mean ') +
                        format(c.mean) +
                        t('　中位数 ', '　Median ') +
                        format(c.median) +
                        t('　范围 ', '　Range ') +
                        format(c.min) +
                        ' – ' +
                        format(c.max)
                      : ''}
                  </p>
                  <div className="bars">
                    {c.bars.map(([name, v]) => (
                      <div key={name} title={name + ' / ' + v}>
                        <span
                          style={{
                            height:
                              Math.max(1, (84 * v) / Math.max(...c.bars.map((x) => x[1]))) +
                              'px',
                          }}
                        />
                        <small>{name}</small>
                      </div>
                    ))}
                  </div>
                  <div className="row gap-2 mt-4">
                    <input
                      value={meaning}
                      onChange={(e) => M(e.target.value)}
                      placeholder={t(
                        '补充或更正字段含义',
                        'Explain or correct this field’s meaning',
                      )}
                    />
                    <button
                      className="outline"
                      onClick={() =>
                        task(t('保存字段', 'Saving field'), async () => {
                          setP(await api('dictionary', { name: col, value: meaning }))
                          notify(t('字段说明已保存', 'Field description saved'))
                        })
                      }
                    >
                      {t('保存', 'Save')}
                    </button>
                  </div>
                </section>
              )}
              <h3 className="mt-6 mb-3">{t('字段概览', 'Field overview')}</h3>
              <Grid
                data={d.columns.map((x) => ({
                  [t('字段', 'Field')]: x.name,
                  [t('类型', 'Type')]: systemText(x.type),
                  [t('唯一值', 'Unique')]: x.unique,
                  [t('缺失', 'Missing')]: x.missing,
                  [t('均值', 'Mean')]: x.mean ?? '—',
                  [t('含义', 'Definition')]: p.dictionary[x.name] || '—',
                }))}
              />
            </>
          )}
        </>
      )}
    </div>
  )
}

export function Background() {
  const {
    p,
    setP,
    task,
    overview,
    cfg,
    setModal,
    backgroundText: text,
    editBackground: T,
    activities,
    tidyBackground,
    undoTidy,
    clearBackground,
    backgroundDirty,
  } = useLab()
  const job = activities.background
  const working = job?.status === 'running'
  const [sources, setSources] = useState<any[]>([])
  const [preview, previewImage] = useState<any>()
  const [query, setQuery] = useState('')
  return (
    <div className="page">
      <div className="row spread">
        <h1>{t('项目背景', 'Project background')}</h1>
        <button
          className="outline"
          disabled={working || !!job?.pendingDraft}
          onClick={() => (!cfg.enabled ? setModal('settings') : activities.organize())}
        >
          <Sparkles />
          {working ? t('正在整理…', 'Organizing…') : t('AI 整理背景', 'Organize with AI')}
        </button>
      </div>
      {job?.pendingDraft && (
        <section className="panel mt-3">
          <b>{t('AI 整理稿 · 已保留当前编辑', 'AI draft · Your edits are intact')}</b>
          <p className="whitespace-pre-wrap my-3 max-h-60 overflow-auto">{job.pendingDraft}</p>
          <div className="row gap-3">
            <button
              className="outline"
              onClick={() => {
                tidyBackground(job.pendingDraft)
                activities.dismiss(job)
              }}
            >
              {t('使用整理稿', 'Use AI draft')}
            </button>
            <button className="link" onClick={() => activities.dismiss(job)}>
              {t('保留当前版本', 'Keep my version')}
            </button>
          </div>
        </section>
      )}
      {job?.error && <p className="warning">{job.error}</p>}
      <p className="muted my-4">
        {t(
          '确认后用于后续分析，可随时查看历史版本。',
          'Confirmed notes inform future analyses. Earlier versions remain available.',
        )}
      </p>
      <textarea
        rows={13}
        placeholder={t(
          '分析目标、数据来源和关键定义…',
          'Goals, data sources and key definitions…',
        )}
        value={text}
        onChange={(e) => T(e.target.value)}
      />
      <div className="end my-4">
        {backgroundDirty && (
          <button className="link mr-auto" onClick={undoTidy || clearBackground}>
            {undoTidy
              ? t('恢复 AI 整理前的内容', 'Undo AI changes')
              : t('撤销未确认的修改', 'Discard unconfirmed changes')}
          </button>
        )}
        <button
          className="primary"
          disabled={!text.trim()}
          onClick={() =>
            task(t('保存项目背景', 'Saving project background'), async () => {
              setP(await api('saveBackground', { text, instance: p.instance }))
              clearBackground()
              overview()
            })
          }
        >
          <Check />
          {t('确认并继续', 'Confirm and continue')}
        </button>
      </div>
      <ProjectFacts key={p.instance} />
      <h3>{t('参考资料库', 'Project references')}</h3>
      <p className="muted my-2">
        {t('支持 DOCX、PPTX、PDF 和文本。', 'Search local DOCX, PPTX, PDF and text files. ')}
        {cfg.documents
          ? cfg.document_images
            ? t(
                '整理时可查阅文件名、相关文字和图片。',
                'Background drafts can use file names, relevant text and images.',
              )
            : t(
                '整理时可查阅文件名和相关文字。',
                'Background drafts can use file names and relevant text.',
              )
          : t('参考资料共享已关闭。', 'Sharing reference material is off.')}
      </p>
      <div className="row gap-2 mb-3">
        <input
          className="flex-1"
          aria-label={t('查阅项目资料', 'Search project references')}
          placeholder={t('输入关键词或页码', 'Enter a keyword or page number')}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button
          className="outline"
          onClick={() =>
            task(t('查阅本地资料', 'Searching local references'), async () => {
              const docs = await api('lookup', { query, instance: p.instance })
              setSources(
                docs.length
                  ? docs
                  : [
                      {
                        name: t('没有找到匹配的资料', 'No matching references'),
                        text: t(
                          '可更换关键词、输入页码或添加项目参考文件。',
                          'Try a different keyword, enter a page number or add reference files.',
                        ),
                      },
                    ],
              )
            })
          }
        >
          {t('查阅原文', 'Find passages')}
        </button>
      </div>
      {sources.map((d, i) => (
        <details key={i} className="panel">
          <summary>
            {d.name}　{d.location}
          </summary>
          <pre>{d.text}</pre>
          {d.image_status && (
            <p>
              {d.image_status}　
              <button
                className="link"
                onClick={() =>
                  task(t('预览内嵌图片', 'Loading embedded image'), async () => {
                    previewImage(await api('reference', { source: d, instance: p.instance }))
                  })
                }
              >
                {t('在本机查看图片', 'View image locally')}
              </button>
            </p>
          )}
        </details>
      ))}
      {preview && (
        <Modal title={preview.name + ' · ' + preview.location} close={() => previewImage(null)}>
          {preview.image && (
            <img
              src={preview.image}
              alt={t('原文内嵌图片', 'Image from source document')}
              className="w-full"
            />
          )}
          {preview.warning && <p className="warning">{preview.warning}</p>}
        </Modal>
      )}
      <h3 className="mt-6 mb-2">{t('历史版本', 'Earlier versions')}</h3>
      {p.background
        .slice()
        .reverse()
        .map((s, i) => (
          <details className="panel" key={i}>
            <summary>{s.time.replace('T', ' ')}</summary>
            <pre>{s.text}</pre>
            <button className="link" onClick={() => T(s.text)}>
              {t('载入此版', 'Load this version')}
            </button>
          </details>
        ))}
    </div>
  )
}
export function Questions() {
  const {
    p,
    cfg,
    task,
    setModal,
    setFile,
    setView,
    draft,
    setP,
    ask,
    setAsk,
    exploration,
    cancelRun,
  } = useLab()
  const { pending, task_id, items: suggest = [], error, findings = [] } = exploration
  const [showAll, setShowAll] = useState(false)
  useEffect(() => setShowAll(false), [task_id])
  const cancelling = exploration.cancelling
  const ready = p.selected.length > 0
  const completed = p.nodes.filter((node) => node.result).length
  const explore = () => exploration.explore(ask)
  const refresh = () => exploration.explore(exploration.direction, exploration.fromAssistant)
  const send = (question: string, sampleToken?: string) =>
    draft(
      sampleToken
        ? { question, instance: p.instance, sample_token: sampleToken }
        : { question, instance: p.instance, summary_only: true },
    )
  return (
    <div className="page">
      <h1>{p.name}</h1>
      <div className="row gap-3 mt-2 mb-6 muted">
        <span>
          {p.files.length}{' '}
          {t('个本地文件', p.files.length === 1 ? 'local file' : 'local files')}
        </span>
        ·
        <span>
          {completed} {t('次分析', completed === 1 ? 'analysis' : 'analyses')}
        </span>
        ·
        <button className="link" onClick={() => setView('background')}>
          {p.background.length
            ? t('查看项目背景', 'View background')
            : t('补充项目背景', 'Add background')}{' '}
          <ChevronRight size={13} />
        </button>
      </div>
      <section className="questionBox">
        <h2>{t('你想从数据中了解什么？', 'What would you like to learn from your data?')}</h2>
        <textarea
          value={ask}
          onChange={(e) => setAsk(e.target.value)}
          onKeyDown={(e) => {
            if (e.ctrlKey && e.key === 'Enter' && ask.trim() && ready) send(ask)
          }}
          placeholder={t(
            '输入问题，或留空探索数据…',
            'Ask a question or leave blank to explore…',
          )}
          rows={3}
        />
        <div className="row spread gap-2">
          {pending ? (
            <span className="row gap-2 text-sm" role="status">
              <Loader2 size={15} className="animate-spin accent" />
              {cancelling
                ? t('正在取消…', 'Cancelling…')
                : t('正在后台探索… ', 'Exploring in the background… ') +
                  (systemText(exploration.stage) || t('本地检查数据', 'Checking local data'))}
              <button
                className="link"
                disabled={!task_id || cancelling}
                onClick={() => cancelRun(task_id)}
              >
                {t('取消探索', 'Cancel exploration')}
              </button>
            </span>
          ) : (
            <button
              className="link text-sm"
              title={
                t(
                  '在本机计算，仅返回汇总结果。',
                  'Calculations run locally. Only summaries are returned.',
                ) +
                (cfg.documents
                  ? t('可按需发送相关资料文字。', ' Relevant document text may also be shared.')
                  : '')
              }
              disabled={!ready}
              onClick={explore}
            >
              <Sparkles />
              {t('帮我探索数据', 'Explore my data')}
            </button>
          )}
          <button
            className="primary"
            disabled={!ready || !ask.trim()}
            onClick={() => send(ask)}
          >
            <ArrowRight />
            {t('生成方案', 'Create plan')}
          </button>
        </div>
      </section>
      {ready && <InputReview question={ask} submit={(sampleToken) => send(ask, sampleToken)} />}
      {!ready && <p className="muted mt-3">{t('请先选择数据。', 'Select data to start.')}</p>}
      {ready && !cfg.enabled && (
        <p className="muted mt-3">
          {t('当前仅可本机初查。', 'Local checks only. ')}
          <button className="link" onClick={() => setModal('settings')}>
            {t('启用模型', 'Enable a model')}
          </button>{' '}
          {t('后可推荐问题、生成方案。', ' for suggestions and plans.')}
        </p>
      )}
      {ready && (
        <ExplorationRecord
          overview
          record={exploration.exploration}
          pending={pending}
          interrupted={['failed', 'cancelled'].includes(exploration.status)}
          findings={findings}
        />
      )}
      {error && (
        <p role="alert" className="warning">
          {systemText(error)}{' '}
          <button className="link" onClick={refresh}>
            {t('重新探索', 'Try again')}
          </button>
        </p>
      )}
      {ready && suggest.length > 0 && (
        <section aria-label={t('AI 建议的问题', 'Suggested questions')} aria-live="polite">
          <div className="sectionTitle mt-5">
            <h3>{t('AI 建议的问题', 'Suggested questions')}</h3>
            <small>{t('点击问题生成方案', 'Select a question to create a plan')}</small>
            <button className="link ml-auto" onClick={refresh} disabled={pending}>
              <RefreshCw size={14} /> {t('换一批问题', 'New suggestions')}
            </button>
          </div>
          {(showAll ? suggest : suggest.slice(0, 3)).map((s) => (
            <button
              className="promptItem"
              key={s.question}
              onClick={() =>
                draft({ question: s.question, exploration_id: task_id, instance: p.instance })
              }
            >
              <span className="tile">
                <Lightbulb size={17} />
              </span>
              <span className="text-left break-words min-w-0">
                <b>{s.question}</b>
                <small className="block mt-1">
                  {[s.fields, s.reason, s.expected].filter(Boolean).join(' · ')}
                </small>
                {s.evidence_ids?.length > 0 && (
                  <small className="block mt-1 accent">
                    {t('依据', 'Evidence')}　{s.evidence_ids.join(t('、', ', '))}
                  </small>
                )}
              </span>
              <ArrowRight size={16} className="ml-auto" />
            </button>
          ))}
          {suggest.length > 3 && (
            <button className="link mt-2" onClick={() => setShowAll(!showAll)}>
              {showAll
                ? t('收起', 'Show fewer')
                : t(
                    '查看其余 ' + (suggest.length - 3) + ' 个方向',
                    'Show ' + (suggest.length - 3) + ' more',
                  )}
            </button>
          )}
        </section>
      )}
      <div className="sectionTitle mt-6">
        <h3>
          {t('参与分析的数据', 'Analysis inputs')}{' '}
          <small>　{t('已选 ' + p.selected.length, p.selected.length + ' selected')}</small>
        </h3>
        <button className="link" onClick={() => setModal('import')}>
          <Plus />
          {t('添加文件', 'Add files')}
        </button>
      </div>
      <div className="sourceList">
        {p.files.map((f) => (
          <div key={f.path} className="source">
            <input
              type="checkbox"
              checked={p.selected.some((x) => x.path === f.path)}
              onChange={(e) => {
                const items = e.target.checked
                  ? [...p.selected, { path: f.path, key: '' }]
                  : p.selected.filter((x) => x.path !== f.path)
                task(t('选择输入', 'Selecting inputs'), async () =>
                  setP(await api('select', { items })),
                )
              }}
            />
            <button
              className="row gap-2 grow min-w-0"
              onClick={() => {
                setFile(p.selected.find((x) => x.path === f.path) || f)
                setView('data')
              }}
            >
              <span className="truncate">{f.path}</span>
              {f.changed && <span className="changed">{t('已变更', 'Changed')}</span>}
              <small className="ml-auto">
                {systemText(f.kind)} · {size(f.size)}
              </small>
              <ChevronRight size={14} />
            </button>
          </div>
        ))}
        {!p.files.length && <Empty>{t('暂无文件', 'No files yet')}</Empty>}
      </div>
    </div>
  )
}

export function Assistant() {
  const {
    p,
    cfg,
    n: node,
    selectPath,
    setP,
    setError,
    chat,
    activeChat,
    chatIsCurrent,
    updateChat,
    setQuote,
    task,
    draft,
    start,
    overview,
    exploration,
    cancelRun,
    setModal,
    setView,
    editChart,
    drawing,
  } = useLab()
  const n = node?.incomplete ? null : node
  const [action, setAction] = useState<any>()
  const { text: msg = '', quote, pending: waiting, error: sendError, cancelled } = chat
  const locked = !!activeChat || (!n && exploration.pending)
  const persisted = waiting && n?.messages.some((m) => m.request_id === waiting.id)
  const activeStep = p.slice?.at.run_id === n?.id ? p.slice?.at.op_id : n?.ops?.at(-1)?.id
  const end = useRef<HTMLDivElement>(null)
  const suggested = exploration.items?.length || 0
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [
    n?.id,
    activeStep,
    n?.messages?.length,
    waiting?.id,
    waiting?.cancelling,
    sendError,
    exploration.task_id,
    exploration.pending,
  ])
  const send = async (text: string) => {
    if (!text.trim() || locked) return
    if (!cfg.enabled) return setModal('settings')
    if (!n && !p.selected.length)
      return setError(t('请先选择参与分析的数据文件', 'Select at least one input file first.'))
    const value = (quote ? t('[引用 ', '[Quote ') + quote.text + '] ' : '') + text.trim()
    const at = n && (quote?.at || (p.slice?.at.run_id === n.id ? p.slice.at : { run_id: n.id }))
    const instance = p.instance
    const request_id = crypto.randomUUID()
    // A quote may refer to a different step. Return to the draft's own step
    // when reopening this pending conversation from elsewhere in the project.
    const pending = { id: request_id, value, at: n && { run_id: n.id, op_id: activeStep } }
    if (!updateChat({ pending, error: '', cancelled: false })) return
    const finish = (patch) => updateChat({ pending: undefined, ...patch }, request_id)
    if (!n) {
      overview()
      await exploration.explore(value, true, (result) => {
        if (result.status === 'cancelled') finish({ cancelled: true })
        else if (result.status === 'failed') finish({ error: result.error })
        else finish({ text: '', quote: null })
      })
      return
    }
    try {
      const reply = await api('chat', { node_id: n.id, text: value, at, instance, request_id })
      if (reply?.cancelled) {
        finish({ cancelled: true })
        return
      }
    } catch (e: any) {
      finish({ error: e.message })
      return
    }
    // Keep the user bubble visible until the persisted pair replaces it.
    if (!updateChat({ pending: { ...pending, accepted: true }, text: '', quote: null }, request_id))
      return
    try {
      const next = await api('state')
      setP((prev) =>
        prev?.instance === instance &&
        next.instance === instance &&
        prev.paths.revision <= next.paths.revision
          ? next
          : prev,
      )
    } catch (e: any) {
      setError(
        t(
          '追问已提交，未能刷新记录。请重新打开项目查看。',
          'Your follow-up was sent. Reopen this project to refresh the conversation.',
        ),
      )
    } finally {
      finish({ error: '' })
    }
  }
  const cancelMessage = async () => {
    if (!waiting || waiting.cancelling || waiting.accepted) return
    const { id } = waiting
    const patch = (values) => updateChat({ pending: { ...waiting, ...values } }, id)
    if (!patch({ cancelling: true, cancelError: '' })) return
    try {
      if (!n) {
        await exploration.cancelAssistant()
        return
      }
      // Cancellation can reach the bridge before the request is registered.
      while (chatIsCurrent(id)) {
        const result = await api('cancelChat', { request_id: id })
        if (result?.cancelled) {
          updateChat({ pending: undefined, cancelled: true }, id)
          return
        }
        if (result?.cancelled === false) {
          patch({ accepted: true })
          return
        }
        await new Promise((resolve) => window.setTimeout(resolve, 180))
      }
    } catch (e: any) {
      patch({
        cancelling: false,
        cancelError: e.message || t('未能取消，请重试。', 'Couldn’t cancel. Try again.'),
      })
    }
  }
  const apply = (m) => {
    const at = m.at || { run_id: n.id, op_id: n.ops?.at(-1)?.id }
    if (at.run_id !== n.id)
      return setError(t('请先回到原运行版本', 'Return to the original run first.'))
    if (m.intent === 'chart') return editChart({ request: m.request, at })
    if (m.intent === 'split' || m.intent === 'merge') {
      return task(t('调整步骤', 'Updating steps'), async () =>
        setP(
          await api('regroup', {
            id: n.id,
            ops: m.op_ids,
            mode: m.intent,
            instance: p.instance,
          }),
        ),
      )
    }
    if (
      m.intent === 'save' ||
      (['branch', 'new'].includes(m.intent) && m.through && m.through !== 'root')
    ) {
      const id = m.through || at.op_id
      const op = n.ops?.find((o) => o.id === id)
      const output = n.evidence?.[id]
      if (!op || !Object.keys(output?.ports || {}).length)
        return setError(
          t(
            '这一步没有完整的中间表，请选择有数据输出的步骤。',
            'This step has no complete intermediate table. Select a step with a data output.',
          ),
        )
      setAction({ m: { ...m, at }, item: { ...op, output } })
      return
    }
    draft({
      question: m.intent === 'new' ? m.question || m.request : n.question,
      parent: n.id,
      new: m.intent === 'new',
      origin_at: at,
      from_root: m.through === 'root',
      request: m.request,
    })
  }
  return (
    <div className="assistant">
      {action && action.m.at.run_id === n?.id && (
        <SaveDataset
          item={action.item}
          close={() => setAction(null)}
          onReady={
            action.m.intent === 'save'
              ? null
              : (ref) =>
                  draft({
                    question: action.m.question || n.question,
                    parent: n.id,
                    new: action.m.intent === 'new',
                    request: action.m.request,
                    origin_at: action.m.at,
                    ref,
                    reuse: true,
                  })
          }
        />
      )}
      <div className="assistantTitle">
        <span className="spark">
          <Sparkles size={17} />
        </span>
        <h3>{t('AI 助手', 'AI assistant')}</h3>
        <span className="grow" />
        <button title={t('新问题', 'New question')} className="icon" onClick={start}>
          <SquarePen />
        </button>
      </div>
      <div className="context">
        <span className="greenDot" />
        <span className="truncate">
          {n
            ? p.question_numbers[n.qid] +
              ' / ' +
              (p.slice?.at.run_id === n.id
                ? p.slice.steps.at(-1)?.title || t('原始数据', 'Source data')
                : concise(n.plan.name))
            : t('项目 / ', 'Project / ') + p.name}
        </span>
      </div>
      <div className="thread">
        {cfg.enabled && !waiting && (n ? !n.messages.length : !exploration.fromAssistant) && (
          <p className="botIntro">
            {n
              ? t(
                  '可追问所选步骤，或引用图表和数据。',
                  'Ask about the selected step or quote a chart or table.',
                )
              : t(
                  '可在项目概览中查看推荐问题。',
                  'Suggested questions appear in Project overview.',
                )}
          </p>
        )}
        {!cfg.enabled && (
          <button className="setupHint" onClick={() => setModal('settings')}>
            {t('模型尚未启用。', 'No model enabled. ')}
            <span>{t('配置 AI 接口 ↗', 'Set up AI ↗')}</span>
          </button>
        )}
        {!n && !waiting && !exploration.fromAssistant && (
          <div className="suggestions">
            <button onClick={() => setView('background')}>
              {t('整理项目背景', 'Edit project background')} <BookOpen size={14} />
            </button>
            <button onClick={() => setView('data')}>
              {t('查看数据分布', 'View distributions')} <ChartNoAxesCombined size={14} />
            </button>
          </div>
        )}
        {!n && !waiting && exploration.fromAssistant && (
          <>
            <div className="bubble user">{exploration.direction}</div>
            <div className="bubble assistant" role="status">
              {exploration.pending ? (
                <div className="row spread gap-2">
                  <span>
                    {exploration.cancelling
                      ? t('正在取消…', 'Cancelling…')
                      : systemText(exploration.stage) ||
                        t(
                          '正在根据已选数据生成问题…',
                          'Generating questions for the selected data…',
                        )}
                  </span>
                  <button
                    className="link"
                    disabled={!exploration.task_id || exploration.cancelling}
                    onClick={() => cancelRun(exploration.task_id)}
                  >
                    {t('取消', 'Cancel')}
                  </button>
                </div>
              ) : (
                systemText(exploration.error) ||
                (exploration.status === 'cancelled'
                  ? t('已取消探索。', 'Exploration cancelled.')
                  : t(
                      '已在项目概览推荐 ' + suggested + ' 个问题。',
                      suggested +
                        (suggested === 1 ? ' question is' : ' questions are') +
                        ' ready in Project overview.',
                    ))
              )}
              {!exploration.pending && exploration.items?.length > 0 && (
                <button className="link mt-2" onClick={overview}>
                  {t('查看建议', 'View suggestions')} <ArrowRight size={14} />
                </button>
              )}
            </div>
          </>
        )}
        {n?.messages.map((m, i) => (
          <div className={'bubble ' + m.role} key={i}>
            {m.role === 'assistant' && (m.model || n.plan.engine === 'local') && (
              <small className="muted block mb-1">
                {m.model || t('旧版记录', 'Legacy record')}
              </small>
            )}
            {m.role === 'user' && m.at?.run_id === n.id && m.at.op_id !== activeStep && (
              <button className="link mb-1" title={m.at.title} onClick={() => selectPath(m.at)}>
                {t('回到提问位置 ·', 'Back to question ·')}{' '}
                {concise(m.at.title || t('原始输入', 'Original input'))}{' '}
                <ArrowRight size={13} />
              </button>
            )}
            <Md userMessage={m.role === 'user'}>{m.text}</Md>
            {m.role === 'assistant' && m.exploration && (
              <ExplorationRecord record={m.exploration} />
            )}
            {m.record_scope && (
              <small className="muted">
                {t('数据输入', 'Shared data')}　{scopeLabel[m.record_scope]}　
                {attemptedScope(m.record_scope, m.attempted_record_scope)}
              </small>
            )}
            {m.references?.map((ref, j) => {
              const target = p.nodes.find((x) => x.id === ref.run_id)
              return (
                target && (
                  <button key={j} className="pill mt-2" onClick={() => selectPath(ref)}>
                    {p.question_numbers[target.qid]} · {target.plan.name}{' '}
                    {target.serial ? ' #' + target.serial : ''}
                  </button>
                )
              )
            })}
            {['new', 'branch', 'chart', 'split', 'merge', 'save'].includes(m.intent) && (
              <button
                className="link mt-2"
                disabled={m.intent === 'chart' && !!drawing}
                onClick={() => apply(m)}
              >
                {m.intent === 'save'
                  ? t('另存数据', 'Save data as')
                  : m.intent === 'split' || m.intent === 'merge'
                    ? t('确认调整显示', 'Apply display changes')
                    : m.intent === 'chart'
                      ? t('重新绘图', 'Redraw chart')
                      : m.intent === 'new'
                        ? t('创建新问题', 'Create new question')
                        : t('查看新方案', 'View new plan')}{' '}
                <ArrowRight size={14} />
              </button>
            )}
          </div>
        ))}
        {waiting && !persisted && (
          <>
            <div className="bubble user">
              <Md userMessage>{waiting.value}</Md>
            </div>
            <ChatProgress
              key={waiting.id}
              request={waiting}
              onCancel={cancelMessage}
              exploration={n ? undefined : exploration}
            />
          </>
        )}
        {activeChat && !waiting && (
          <button
            className="link mt-2"
            onClick={() => (activeChat.at ? selectPath(activeChat.at) : overview())}
          >
            {t('返回正在等待回复的对话', 'Return to the pending conversation')}
            <ArrowRight size={14} />
          </button>
        )}
        {cancelled && (
          <p role="status" className="muted">
            {n
              ? t('已取消追问，输入已保留。', 'Cancelled. Your draft is still here.')
              : t('已取消探索，输入已保留。', 'Exploration cancelled. Your draft is still here.')}
          </p>
        )}
        {sendError && (
          <p className="warning" role="alert">
            {systemText(sendError)}　
            {t('输入已保留，可重新发送。', 'Your draft is still here. You can send it again.')}
          </p>
        )}
        <div ref={end} />
      </div>
      <div className="composer">
        {!!quote && !waiting && (
          <button className="quote" onClick={() => setQuote('')}>
            <span className="truncate">{quote.text}</span>
            <X size={13} />
          </button>
        )}
        <textarea
          rows={3}
          placeholder={
            locked
              ? t('等待回复中…', 'Waiting for a reply…')
              : n
                ? t('追问当前分析…', 'Ask about this analysis…')
                : t('输入探索方向…', 'Enter a topic to explore…')
          }
          value={waiting ? '' : msg}
          disabled={locked}
          onChange={(e) => updateChat({ text: e.target.value, error: '', cancelled: false })}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              send(msg)
            }
          }}
        />
        <div className="row spread">
          <button
            className="icon"
            title={t('添加文件', 'Add files')}
            disabled={locked}
            onClick={() => setModal('import')}
          >
            <Paperclip />
          </button>
          <small>{t('Shift + Enter 换行', 'Shift + Enter for a new line')}</small>
          <button
            className="send"
            title={t('发送', 'Send')}
            disabled={!msg.trim() || locked}
            onClick={() => send(msg)}
          >
            <ArrowUp />
          </button>
        </div>
      </div>
    </div>
  )
}
