import { t, english, systemText, findingText } from './i18n'
import { useState, useEffect, useRef } from 'react'
import { ActiveRun, StageOutline } from './jobs'
import { ExplorationRecord } from './Exploration'
import katex from 'katex'
import {
  Play,
  Database,
  ChevronRight,
  ArrowRight,
  Quote,
  Save,
  SquarePen,
  MessageCircleQuestion,
  ScanEye,
} from 'lucide-react'
import {
  api,
  useLab,
  Status,
  Grid,
  Modal,
  format,
  primaryMetric,
  metricLabel,
  scopeLabel,
  attemptedScope,
  running,
  label as concise,
  filename,
} from './common'
import { Evidence } from './analysis'
import { SaveDataset } from './SaveDataset'
import { PlanEditor } from './PlanEditor'

function MathView({ value, symbols }) {
  const [key, K] = useState('')
  const html = (s) => ({
    __html: katex.renderToString(s, {
      throwOnError: false,
      trust: false,
      output: 'html',
      maxExpand: 500,
    }),
  })
  return (
    <div className="math">
      <div
        className="formula"
        dangerouslySetInnerHTML={html(value)}
        onClick={(e) => {
          const label = (e.target as HTMLElement).innerText?.trim()
          const k = Object.keys(symbols).find((k) => k.includes(label))
          if (k) K(k)
        }}
      />
      <div className="row gap-2 flex-wrap">
        {Object.keys(symbols).map((k) => (
          <button
            className={'symbol ' + (key === k ? 'on' : '')}
            key={k}
            onClick={() => K(k)}
            dangerouslySetInnerHTML={html(k)}
          />
        ))}
        {key ? (
          <span>{symbols[key]}</span>
        ) : (
          <small>{t('点击符号查看含义', 'Select a symbol to see its meaning')}</small>
        )}
      </div>
    </div>
  )
}
function stepResult(group, preferred?: string) {
  if (!group?.items?.length || !group.items.every((item) => item.output)) return null
  const before = group.items[0].output.before
  const last = group.items.at(-1).output
  const after = last.ports?.rows?.rows
  const changed = before != null && after != null && before !== after
  const result = primaryMetric(last.metrics, preferred)
  if (changed && (!result || result[0] !== preferred)) {
    return (
      <small className="block">
        {format(before)} → {format(after)} {t('行', after === 1 ? 'row' : 'rows')}
      </small>
    )
  }
  if (!result) return null
  const [name, value] = result
  const unit = name.match(
    /\s*[（(](毫秒|秒|分钟|小时|天|元|万元|%|人|个|次|行|条|克|千克|米|厘米|毫米|ms|s|min|kg|g|mm|cm|km|USD|CNY)[)）]$/i,
  )
  const label = unit ? name.slice(0, unit.index).trim() : name
  return (
    <small className="flex gap-2" title={name + ' ' + format(value)}>
      <span className="truncate">{label}</span>
      <span className="shrink-0 tabular-nums">
        {metricLabel(name, value)}
        {unit ? ' ' + unit[1] : ''}
      </span>
    </small>
  )
}

function Sources({ node }) {
  const { p, task } = useLab()
  const [doc, show] = useState<any>()
  if (!node.references?.length && !node.unread?.length) return null
  return (
    <details className="panel mt-3">
      <summary>
        {t('方案参考资料', 'Plan references')} · {node.references?.length || 0}
        {t(' 个片段', node.references?.length === 1 ? ' excerpt' : ' excerpts')}
      </summary>
      {node.unread?.map((path) => (
        <p className="warning" key={path}>
          {t('未能读取', 'Could not read')} {path}
        </p>
      ))}
      {node.references?.map((source, i) => (
        <div key={i}>
          <button
            className="link"
            onClick={() =>
              task(t('查看原文', 'View source'), async () =>
                show(await api('reference', { source, instance: p.instance })),
              )
            }
          >
            {source.name}　{source.location}
          </button>
          <small>{systemText(source.image_status)}</small>
        </div>
      ))}
      {doc && (
        <Modal title={doc.name + ' · ' + doc.location} close={() => show(null)}>
          <p className="whitespace-pre-wrap">{doc.text}</p>
          {doc.image && (
            <img
              src={doc.image}
              alt={t('原文内嵌图片', 'Image embedded in source')}
              className="w-full"
            />
          )}
          {doc.warning && <p className="warning">{systemText(doc.warning)}</p>}
        </Modal>
      )}
    </details>
  )
}

// Recheck the exact table when opening a proposal. The cache may have changed
// since planning. Only the user can choose to replay missing operations.
function useStageInput(n, instance) {
  const { task, reload } = useLab()
  const [attempt, retry] = useState(0)
  const [check, set] = useState<any>()
  const staged = !n.folder && n.roadmap?.index > 0 && !n.new && !n.from_root
  const legacy = staged && !n.stage_parent && !n.stage_edit && !n.diff?.kind
  const ref =
    !n.folder && !legacy
      ? n.resume?.ref || Object.values(n.resume?.ports || {})[0] || n.reuse_ref
      : null
  const key = ref && JSON.stringify([instance, n.id, n.revision, ref, attempt])
  const args = { ref, instance, stage_draft: n.id }
  useEffect(() => {
    if (!key) return
    let active = true
    api('resolveOutput', args)
      .then((result) => {
        if (active) set({ key, ...result })
      })
      .catch((e) => {
        if (active) set({ key, state: 'unavailable', reason: e.message })
      })
    return () => {
      active = false
    }
  }, [key])
  if (legacy)
    return {
      blocked: true,
      notice: (
        <div className="warning">
          <p>
            {t(
              '旧提案尚未核对前序结果。可保留当前方案，重新连接这条分支已保存的结果，再确认计算范围。',
              'This older proposal has unverified inputs. Reconnect the saved results on this branch to check what will run. Your plan will be kept.',
            )}
          </p>
          <button
            className="link"
            onClick={() =>
              task(t('核对前序结果', 'Checking earlier results'), async () => {
                await api('manualPlan', {
                  instance,
                  node_id: n.id,
                  plan: n.plan,
                  revision: n.revision,
                  from_root: false,
                })
                await reload()
              })
            }
          >
            {t('沿用前序结果', 'Reconnect earlier results')}
          </button>
        </div>
      ),
    }
  if (!ref) return { blocked: false }
  if (check?.key !== key)
    return {
      blocked: true,
      notice: <p className="muted">{t('正在核对前序结果…', 'Checking earlier results…')}</p>,
    }
  if (check.state === 'ready') return { blocked: false, rows: check.data.rows }
  return {
    blocked: true,
    notice: (
      <div className="warning">
        {check.state === 'replay_required' ? (
          <>
            <p>
              {english()
                ? `The saved table is missing or damaged. Recalculate these steps without calling AI to restore it. ${check.steps.join(' → ')}.`
                : `中间表已清理或损坏。需按原方案复算「${check.steps.join(' → ')}」来恢复，不调用 AI。`}
            </p>
            <button
              className="link"
              onClick={() =>
                task(t('正在复算中间表', 'Restoring table'), async () => {
                  await api('restoreOutput', { ...args, ref: check.ref || ref })
                  retry((i) => i + 1)
                })
              }
            >
              {t('确认复算中间表', 'Restore table')}
            </button>
          </>
        ) : (
          <>
            <p>
              {t('无法沿用前序结果。', 'Earlier results cannot be reused. ')}
              {systemText(check.reason)}
            </p>
            <button className="link" onClick={() => retry((i) => i + 1)}>
              {t('重新检查', 'Check again')}
            </button>
          </>
        )}
      </div>
    ),
  }
}

// Keep the surrounding rule visible when only a threshold, method or clause changed.
function changedText(before, after) {
  if (!before || !after || before === after) return null
  let left = 0,
    right = 0
  const shortest = Math.min(before.length, after.length)
  while (left < shortest && before[left] === after[left]) left++
  while (right < shortest - left && before.at(-1 - right) === after.at(-1 - right)) right++
  // A shared leading digit or unit should not hide the actual numeric change.
  while (
    left > 0 &&
    /[0-9.]/.test(before[left - 1]) &&
    (/[0-9.]/.test(before[left] || '') || /[0-9.]/.test(after[left] || ''))
  )
    left--
  while (
    right > 0 &&
    /[0-9.%]/.test(before.at(-right)) &&
    (/[0-9.]/.test(before.at(-right - 1) || '') || /[0-9.]/.test(after.at(-right - 1) || ''))
  )
    right--
  return {
    left,
    right,
    oldText: before.slice(left, before.length - right),
    newText: after.slice(left, after.length - right),
  }
}

function changeLabel({ before, after }) {
  if (!before) return t('新增 ', 'Add ') + after.title
  if (!after) return t('不再执行 ', 'Skip ') + before.title
  if (before.title !== after.title) return before.title + ' → ' + after.title
  const edit = changedText(before.detail, after.detail)
  if (edit?.oldText && edit.newText && edit.oldText.length + edit.newText.length <= 80)
    return after.title + '　' + edit.oldText + ' → ' + edit.newText
  if (edit && !edit.oldText && edit.newText.length <= 60)
    return (
      after.title +
      '　' +
      (/^(补充|增加|新增|添加)/.test(edit.newText) ? '' : t('补充 ', 'Add ')) +
      edit.newText
    )
  if (edit && !edit.newText && edit.oldText.length <= 60)
    return after.title + '　' + t('去掉 ', 'Remove ') + edit.oldText
  return t('修改 ', 'Revise ') + after.title + t(' 的计算规则', '')
}

// Explain a changed preview rule even when both descriptions are identical.
function previewRule(p) {
  const names = {
    mean: t('均值', 'mean'),
    median: t('中位数', 'median'),
    sum: t('总和', 'sum'),
    count: t('非缺失数', 'non-missing count'),
  }
  const list = (values) => (Array.isArray(values) ? values.join(t('、', ', ')) : '')
  switch (p.op) {
    case 'identity':
      return t('保留原数据', 'Keep input unchanged')
    case 'eq':
      return `${p.field} = ${p.value}`
    case 'range':
      return `${p.min} ≤ ${p.field} ≤ ${p.max}`
    case 'dropna':
      return (
        t('删除含缺失值的行', 'Drop rows with missing values') +
        (p.fields?.length ? ' · ' + list(p.fields) : '')
      )
    case 'pivot':
      return [
        t('按行展开', 'Rows') + ' ' + p.index,
        p.columns + ' (' + list(p.levels) + ')',
        p.field + ' ' + names[p.aggregation],
        p.difference &&
          p.levels?.length === 2 &&
          `${p.difference} = ${p.levels[1]} − ${p.levels[0]}`,
        p.row_count && t('行数', 'Row count') + ' ' + p.row_count,
      ]
        .filter(Boolean)
        .join(' · ')
    default:
      return Object.hasOwn(names, p.op)
        ? t('分组', 'Group by') + ' ' + list(p.group) + ' · ' + p.field + ' ' + names[p.op]
        : t('计算后查看结果', 'Run to see results')
  }
}

function Rule({ label, rule, other }) {
  const edit = changedText(other?.detail, rule.detail)
  const highlight =
    edit?.newText && (edit.left || edit.right) && edit.newText.length < rule.detail.length * 0.75
  return (
    <div>
      <small>{label}</small>
      <div>
        <b>{rule.title}</b>
        <p>
          {highlight ? (
            <>
              {rule.detail.slice(0, edit.left)}
              <mark>{edit.newText}</mark>
              {rule.detail.slice(rule.detail.length - edit.right)}
            </>
          ) : (
            rule.detail
          )}
        </p>
        {rule.formula && <MathView value={rule.formula} symbols={rule.symbols || {}} />}
        {rule.preview && <small>{previewRule(rule.preview)}</small>}
      </div>
    </div>
  )
}

function PlanSummary({ summary }) {
  const [open, toggle] = useState(false)
  const [long, measure] = useState(false)
  const ref = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el || open) return
    const observer = new ResizeObserver(() => measure(el.scrollHeight > el.clientHeight + 2))
    observer.observe(el)
    return () => observer.disconnect()
  }, [open, summary])
  if (!summary) return null
  return (
    <div className="planIntro">
      <p className={open ? '' : 'folded'} ref={ref}>
        {summary}
      </p>
      {(long || open) && (
        <button className="link" aria-expanded={open} onClick={() => toggle(!open)}>
          {open ? t('收起', 'Show less') : t('展开完整思路', 'Read full plan')}
        </button>
      )}
    </div>
  )
}

function PlanChanges({ input }) {
  const { n, p, focus } = useLab()
  const road = n.roadmap
  const diff = n.diff
  const stage = road?.index + 1
  const revision = !!road && !!n.stage_edit
  const advance = !!road && !revision && !!n.stage_parent
  const branch = advance || n.new
  const duplicate = p.nodes.find((x) => x.id === n.duplicate)
  const changes = diff.changes || []
  const oldStages =
    stage === 2 ? t('第 1 阶段', 'Stage 1') : t(`第 1–${stage - 1} 阶段`, `Stages 1–${stage - 1}`)
  const previousMetrics =
    road?.completed?.reduce((count, item) => count + Object.keys(item.metrics || {}).length, 0) || 0
  const count = n.resume?.start ?? n.prefix?.length ?? 0
  const extra = n.resume?.blocks?.length || 0
  const current = extra ? n.ops.slice(count - extra, count) : []
  const currentMetrics = new Set(
    n.resume
      ? n.ops
          .slice(n.resume.begin, count)
          .flatMap((op) => Object.keys(n.inherited?.[op.id]?.metrics || {}))
      : [],
  )
  const metrics = previousMetrics + currentMetrics.size
  const titles = diff.changed || []
  const heading =
    extra && revision
      ? t(
          `第 ${stage} 阶段 · ${titles.length === 1 ? '只重算最后一步' : `从第 ${extra + 1} 个操作开始重算`}`,
          `Stage ${stage} · Rerun the last ${titles.length} operation${titles.length === 1 ? '' : 's'}`,
        )
      : revision
        ? t(`仅重算第 ${stage} 阶段`, `Only stage ${stage} will rerun`)
        : advance
          ? t(`接下来计算第 ${stage} 阶段`, `Next up · Stage ${stage}`)
          : n.from_root
            ? t('从原始数据重新计算', 'Recalculate from source data')
            : branch
              ? t('新分支的计算范围', 'New branch')
              : t('本次计算范围', 'What will run')
  const summary = changes.map(changeLabel)
  return (
    <section className="pathDiff planChanges" aria-label={t('计算范围', 'Calculation scope')}>
      {input.blocked ? (
        input.notice
      ) : (
        <>
          <h3>{heading}</h3>
          {(count > 0 || stage > 1) && (
            <div className="changeRow">
              <b>{t('直接沿用', 'Reuse')}</b>
              <div>
                <details>
                  <summary>
                    {stage > 1 && oldStages}
                    {stage > 1 &&
                      extra > 0 &&
                      (extra === 1
                        ? t(`及「${current[0].title}」`, ` and “${current[0].title}”`)
                        : t(
                            `及本阶段前 ${extra} 个操作`,
                            ` and the first ${extra} operations of this stage`,
                          ))}
                    {count > 0 &&
                      (stage > 1 ? ' · ' : '') +
                        t(
                          `${extra && stage > 1 ? '共 ' : ''}${count} 个操作`,
                          `${count} operation${count === 1 ? '' : 's'}`,
                        )}
                    {input.rows != null &&
                      ' · ' + t(`${format(input.rows)} 行数据`, `${format(input.rows)} rows`)}
                    {metrics > 0 && ' · ' + t(`${metrics} 项指标`, `${metrics} metrics`)}
                  </summary>
                  {road?.completed?.map((s, i) => (
                    <p key={s.run_id}>
                      {t(`第 ${i + 1} 阶段`, `Stage ${i + 1}`)}　{s.title}
                    </p>
                  ))}
                  {count > 0 && (
                    <p>
                      {n.ops
                        .slice(0, count)
                        .map((o) => o.step?.title || o.title)
                        .join(' → ')}
                    </p>
                  )}
                </details>
                {stage > 1 && !n.reuse_ref && !extra && (
                  <p>
                    {t(
                      '上一步未保存中间表，本阶段使用原始数据和已完成的阶段结果。',
                      'No table was saved. This stage uses the source data and earlier results.',
                    )}
                  </p>
                )}
              </div>
            </div>
          )}
          {!branch && !!changes.length && (
            <div className="changeRow">
              <b>{t('本次修改', 'Changes')}</b>
              <div>
                {summary.slice(0, 3).map((line, i) => (
                  <p key={i}>{line}</p>
                ))}
                <details className="ruleDiff">
                  <summary>
                    {t('查看修改前后', 'Compare changes')} · {changes.length}
                  </summary>
                  {changes.map(({ before, after }, i) => (
                    <div key={i}>
                      {before && (
                        <Rule
                          label={after ? t('原方案', 'Before') : t('不再执行', 'Skipped')}
                          rule={before}
                          other={after}
                        />
                      )}
                      {after && (
                        <Rule
                          label={before ? t('新方案', 'After') : t('新增', 'Added')}
                          rule={after}
                          other={before}
                        />
                      )}
                    </div>
                  ))}
                </details>
              </div>
            </div>
          )}
          {!!titles.length && (
            <div className="changeRow computeRow">
              <b>{branch ? t('本次运行', 'Run') : t('需要重算', 'Recalculate')}</b>
              <div>
                {titles.length <= 4 ? (
                  <p>{titles.join(' → ')}</p>
                ) : (
                  <details>
                    <summary>
                      {t(
                        `共 ${titles.length} 个操作，从「${titles[0]}」开始`,
                        `${titles.length} operations, starting with “${titles[0]}”`,
                      )}
                    </summary>
                    <p>{titles.join(' → ')}</p>
                  </details>
                )}
                <p className="muted">
                  {n.resume
                    ? t(
                        '前面的计算规则未变。只重新计算改动的步骤和后续步骤。',
                        'Earlier rules are unchanged. Only the revised step and those that follow need recalculation.',
                      )
                    : revision
                      ? changes.length
                        ? t(
                            '从本阶段第一步开始，按新规则计算后续结果。',
                            'The first operation changed. This stage will run from the start.',
                          )
                        : t(
                            '采纳后按当前方案执行本阶段。',
                            'Approving runs this stage with the current plan.',
                          )
                      : advance
                        ? t('使用前序阶段的结果。', 'Uses the results from the preceding stages.')
                        : n.from_root
                          ? t('已选择从头计算。', 'You chose to start over.')
                          : count
                            ? t('从选定的中间表继续。', 'Continue from the selected table.')
                            : t(
                                '未找到可直接沿用的输入，从原始数据开始。',
                                'No matching input was found. Start from source data.',
                              )}
                </p>
              </div>
            </div>
          )}
          {revision && (
            <p className="changeNote">
              {stage < road.stages.length
                ? t(
                    `原分支和后续结果保留。若要更新第 ${stage + 1} 阶段，请在本次运行后继续分析。`,
                    `Existing results stay on the original branch. Continue after this run to update stage ${stage + 1}.`,
                  )
                : t('原分支的结果保留。', 'The original branch keeps its results.')}
            </p>
          )}
        </>
      )}
      {duplicate && (
        <button className="link" onClick={() => focus(duplicate)}>
          {t('已有相同结果 · 查看', 'View existing result')}
        </button>
      )}
    </section>
  )
}

export function PathView() {
  const {
    p,
    n,
    cfg,
    progress,
    task,
    mention,
    notify,
    run,
    draft,
    reload,
    start,
    focus,
    setP,
    setModal,
  } = useLab()
  const plan = n.plan
  const [idx, I] = useState(-1),
    [pre, V] = useState<any>(),
    [modal, A] = useState('')
  const [editor, setEditor] = useState<any>()
  const [saving, saveItem] = useState<any>()
  const locked = !!n.folder
  const input = useStageInput(n, p.instance)
  const showChanges = !locked && n.parent && n.diff
  const needsReview = n.failure_kind === 'confirmation'
  const selected = p.slice?.at.run_id === n.id ? p.slice : null
  const terminal = selected?.terminal ?? true
  const groups = selected?.steps || []
  const steps = locked
    ? groups.map((g) => ({
        ...g.items[0].step,
        title: g.full_title || g.title,
        short_title: g.title,
        detail: g.items.map((o) => o.step.detail).join(' '),
      }))
    : plan.steps
  const s = steps[idx]
  const last = useRef<HTMLDivElement>(null)
  const results = useRef<HTMLElement>(null)
  const startOfPlan = useRef<HTMLDivElement>(null)
  const completed = locked && terminal && n.status === 'done' && !!n.result
  const atFailure = n.status === 'failed' && selected?.at.op_id === n.stopped_step
  useEffect(() => {
    if (locked && n.status === 'failed' && (terminal || atFailure)) {
      startOfPlan.current?.scrollIntoView({ block: 'start' })
    } else if (locked && (!terminal || p.paths.selection?.op_id) && selected?.at.op_id)
      last.current?.scrollIntoView({ block: 'start' })
  }, [selected?.at.op_id, locked, terminal, p.paths.selection?.op_id, n.status, atFailure])
  function change(item: any, action: string) {
    saveItem({ item, action })
  }
  const regroup = (i, mode) =>
    task(t('调整步骤', 'Adjust steps'), async () => {
      const items =
        mode === 'split' ? groups[i].items : [...groups[i - 1].items, ...groups[i].items]
      setP(
        await api('regroup', { id: n.id, ops: items.map((o) => o.id), mode, instance: p.instance }),
      )
      I(-1)
    })
  const discard = () =>
    task(t('取消提案', 'Discard proposal'), async () => {
      const state = await api('discard', { id: n.id })
      setP(state)
      const prior = state.nodes.find((x) => x.id === state.current)
      if (prior) focus(prior)
      else start()
    })
  const parent = p.nodes.find((x) => x.id === n.parent)
  const preview = () =>
    task(t('计算只读预览', 'Preparing read-only preview'), async () =>
      V(await api('preview', { id: n.id, steps: plan.steps.slice(0, idx + 1) })),
    )
  const save = () =>
    task(t('暂存方案', 'Save draft'), async () => {
      await api('edit', { node_id: n.id, plan, revision: n.revision, status: 'draft' })
      await reload()
      notify(t('草稿已保存', 'Draft saved'))
    })
  const submit = () => {
    if ((!locked || n.can_repair) && !cfg.enabled) return setModal('settings')
    if (!locked && n.plan.engine === 'local')
      return draft({ question: n.question, parent: n.id, request: '', from_root: true })
    if (plan.packages.length) A('approve')
    else run(n, plan)
  }
  const more = (message = '', options = {}) => setEditor({ message, at: selected?.at, ...options })
  const editStep = () => {
    const op = locked ? groups[idx]?.items[0] : undefined
    const position = op ? n.ops?.findIndex((o) => o.id === op.id) : undefined
    const before = n.prefix?.length || 0
    let index = idx
    if (position != null) {
      let offset = before
      index = plan.steps.findIndex((s) => {
        offset += s.operations?.length || 1
        return position >= before && offset > position
      })
    }
    const number = idx + 1 + (locked ? 0 : before)
    more(
      english() ? `Edit step ${number} “${s.title}” — ` : `修改第 ${number} 步「${s.title}」：`,
      {
        index,
        prefixIndex: position < before ? position : undefined,
        manual: !locked,
        changeOp: n.ops && op?.id,
        at: op ? { run_id: n.id, op_id: groups[idx].id } : selected?.at,
      },
    )
  }
  const active = running(n)
  let offset = n.prefix?.length || 0
  const reusedSteps = (plan.steps || []).map((step) => {
    offset += step.operations?.length || 1
    return offset <= (n.resume?.start || 0)
  })
  const inputs = n.inputs
    .map((x) => filename(x.path) + (x.key ? ' / ' + x.key : ''))
    .join(t('、', ', '))
  return (
    <>
      <div className="page reading" ref={startOfPlan}>
        {active && terminal && (
          <ActiveRun job={progress.jobs.find((j) => j.id === n.id && j.root === p.root)} />
        )}
        {(terminal || atFailure) && n.error && (
          <div className="warning">
            {systemText(n.error)}
            {atFailure && !terminal && (
              <button className="link ml-2" onClick={() => focus(n)}>
                {t('查看本次运行并处理', 'Review this run')}
              </button>
            )}
            {n.can_repair && (
              <p className="mt-2">
                {t(
                  '可让 AI 修复错误并按原方案重试。重试会保存为新版本。',
                  'AI can fix the error and retry this plan. Retrying saves a new version.',
                )}
              </p>
            )}
            {(n.can_repair || needsReview) && (
              <button className="link mt-1" onClick={() => setModal('logs')}>
                {t('查看运行记录', 'View run log')}
              </button>
            )}
          </div>
        )}
        {terminal && (
          <div className="row gap-3 runTitle">
            <h1 title={plan.full_name || plan.name}>
              {plan.short_title ||
                (plan.name?.endsWith('…') && plan.full_name?.length <= 24
                  ? plan.full_name
                  : plan.name)}
            </h1>
            {!active && <Status node={n} />}
            <button
              className="mini ml-auto"
              title={t('引用方案', 'Quote plan')}
              onClick={() => mention(t('分析方案 ', 'Plan ') + plan.name)}
            >
              <Quote />
            </button>
          </div>
        )}
        {terminal && n.status === 'done' && n.retry_count > 0 && (
          <button className="link mt-2 text-xs" onClick={() => setModal('logs')}>
            {english()
              ? `Completed after ${n.retry_count} automatic ${n.retry_count === 1 ? 'retry' : 'retries'} · View run log`
              : `自动重试 ${n.retry_count} 次后完成 · 查看运行记录`}
          </button>
        )}
        {n.plan.engine === 'local' && (
          <p className="muted mt-3">
            {t(
              '旧版预设方案 · 保留原记录供查阅',
              'Legacy preset plan · Original record kept for reference',
            )}
          </p>
        )}
        {showChanges && <PlanChanges input={input} />}
        {terminal &&
          !locked &&
          (showChanges && n.roadmap ? (
            <details className="planSummary">
              <summary>{t('方案说明', 'Plan summary')}</summary>
              <p className="intro mt-3">{plan.summary}</p>
            </details>
          ) : (
            <PlanSummary key={n.id + n.revision} summary={plan.summary} />
          ))}
        {terminal && <StageOutline />}
        {terminal &&
          n.request_info?.limits?.map((note, i) => (
            <p className="warning" key={i}>
              {systemText(note)}
            </p>
          ))}
        {terminal && <Sources node={n} />}
        {terminal && <ExplorationRecord record={n.exploration} />}
        {terminal && !!n.findings?.length && (
          <details className="panel mt-3">
            <summary>
              {n.retained_exploration
                ? t('探索依据', 'Exploration findings')
                : t('提出这个问题的依据', 'Evidence for this question')}{' '}
              · {n.findings.length}
              {t(' 项初查', '')}
            </summary>
            {n.findings.map((f) => (
              <p key={f.id}>
                {f.id} ·{' '}
                {f.kind === 'join' && f.source === '跨表检查'
                  ? t('跨表检查', 'Cross-table check')
                  : f.source}{' '}
                {f.key}　{findingText(f)}
              </p>
            ))}
          </details>
        )}
        {terminal && !!n.decisions?.length && (
          <details className="panel mt-3">
            <summary>
              {t('本分支已确认的条件', 'Confirmed conditions for this branch')} ·{' '}
              {n.decisions.length}
            </summary>
            {n.decisions.map((d, i) => (
              <p key={i}>
                {d.question}　{d.answer}
              </p>
            ))}
          </details>
        )}
        {!terminal && <h2>{groups.at(-1)?.title || t('分析输入', 'Analysis inputs')}</h2>}
        {n.missing_folder && (
          <div className="warning">
            {t(
              '运行目录缺失，仍可浏览已保存的摘要。',
              'Run folder missing. You can still view the saved summary.',
            )}
          </div>
        )}
        {terminal && parent && (
          <details className="origin">
            <summary>
              {english()
                ? `Based on “${concise(parent.plan.name)}” · `
                : `基于「${concise(parent.plan.name)}」`}
              {n.stage_edit
                ? t('修改本阶段', 'Edit this stage')
                : n.reuse
                  ? t('复用预处理', 'Reuse prepared data')
                  : t('继续分析', 'Continue analysis')}
            </summary>
            <p>
              {n.request ||
                (n.retained_exploration && !n.run_source
                  ? t(
                      '已保存本地探索结果，未重新计算。',
                      'Saved the local exploration without rerunning it.',
                    )
                  : t('重新运行已保存的方案', 'Rerun saved plan'))}
            </p>
            {parent.plan.cleaning !== plan.cleaning && (
              <p>
                {parent.plan.cleaning} → {plan.cleaning}
              </p>
            )}
            {parent.plan.name !== plan.name && (
              <p>
                {parent.plan.name} → {plan.name}
              </p>
            )}
          </details>
        )}
        <div className="sectionTitle mt-5">
          <h3 className="shrink-0">
            {t('分析步骤', 'Analysis steps')} <small>{steps.length}</small>
          </h3>
          <div className="row gap-2 min-w-0 muted text-xs" title={inputs}>
            <Database size={14} />
            <span className="truncate">{inputs}</span>
          </div>
          {completed && (
            <button
              className="link ml-auto shrink-0"
              onClick={() => results.current?.scrollIntoView({ block: 'start' })}
            >
              {t('查看结果', 'View results')} <ArrowRight size={14} />
            </button>
          )}
        </div>
        <div className="pathList">
          {!locked &&
            !showChanges &&
            n.prefix?.map((o, i) => (
              <div className="pathItem prior" key={o.id}>
                ✓ {o.title} · {t('沿用', 'Reused')}
              </div>
            ))}
          {steps.map((step, i) => (
            <div
              key={i}
              ref={i === steps.length - 1 ? last : undefined}
              className="pathItem"
              data-step={groups[i]?.id || i}
            >
              <button
                className="flowStep"
                aria-label={step.short_title || step.title}
                aria-expanded={idx === i}
                onClick={() => {
                  I(idx === i ? -1 : i)
                  V(null)
                }}
              >
                <span
                  className={
                    'number ' +
                    (locked && groups[i]?.items.every((o) => o.output) ? 'complete' : '')
                  }
                >
                  {i + 1 + (!locked ? n.prefix?.length || 0 : 0)}
                </span>
                <span className="flex-1 min-w-0 text-left">
                  <b className="block" title={step.title}>
                    {step.short_title || step.title}
                  </b>
                  {idx !== i &&
                    (locked ? (
                      stepResult(groups[i], n.result?.primary_metric)
                    ) : (
                      <small className="block truncate" title={step.why || step.detail}>
                        {step.why || step.detail}
                      </small>
                    ))}
                </span>
                {!locked && reusedSteps[i] && (
                  <small className="reuseText">{t('沿用', 'Reused')}</small>
                )}
                {locked && (
                  <small>
                    {n.legacy ? (
                      t('旧版未记录', 'No legacy record')
                    ) : groups[i]?.items.every((o) => o.output) ? (
                      groups[i]?.items.every((o) => o.output?.source_run) ? (
                        t('沿用', 'Reused')
                      ) : (
                        <span className="sr-only">{t('已完成', 'Done')}</span>
                      )
                    ) : i === groups.findIndex((g) => g.items.some((o) => !o.output)) ? (
                      active ? (
                        t('运行中', 'Running')
                      ) : n.status === 'failed' ? (
                        t('失败', 'Failed')
                      ) : (
                        t('未完成', 'Incomplete')
                      )
                    ) : (
                      t('未执行', 'Not run')
                    )}
                  </small>
                )}
                <ChevronRight size={16} />
              </button>
              {idx === i && (
                <div className="stepDetail">
                  {s.short_title && s.short_title !== s.title && !s.title.endsWith('…') && (
                    <p className="stepFullName">{s.title}</p>
                  )}
                  {s.why && s.why !== s.detail && (
                    <>
                      <b>{t('为什么这样做', 'Why this step?')}</b>
                      <p>{s.why}</p>
                    </>
                  )}
                  <b>{t('具体怎么做', 'How it works')}</b>
                  <p>{s.detail}</p>
                  {s.risk && (
                    <>
                      <b>{t('方案预期风险', 'Potential risks in the plan')}</b>
                      <p>{s.risk}</p>
                    </>
                  )}
                  {s.formula && <MathView value={s.formula} symbols={s.symbols || {}} />}
                  <div className="row gap-2 flex-wrap mt-4">
                    {!locked && (
                      <button className="outline" onClick={preview}>
                        <ScanEye />
                        {t('预览数据变化', 'Preview changes')}
                      </button>
                    )}
                    <button className="outline" onClick={editStep}>
                      <SquarePen />
                      {t('修改这一步', 'Edit step')}
                    </button>
                    <button
                      className="link"
                      onClick={() =>
                        mention(
                          t('步骤 ', 'Step ') + (idx + 1) + ' ' + s.title,
                          locked ? { run_id: n.id, op_id: groups[i].id } : undefined,
                        )
                      }
                    >
                      <MessageCircleQuestion />
                      {t('追问', 'Ask a question')}
                    </button>
                    {locked && n.ops && groups[i]?.items.length > 1 && (
                      <button className="link" onClick={() => regroup(i, 'split')}>
                        {t('拆成独立步骤', 'Split into steps')}
                      </button>
                    )}
                    {locked && n.ops && i > 0 && (
                      <button className="link" onClick={() => regroup(i, 'merge')}>
                        {t('与上一步合并', 'Merge with previous step')}
                      </button>
                    )}
                  </div>
                  {pre && (
                    <div className="mt-4">
                      {pre.unavailable ? (
                        <div className="callout">
                          {t(
                            '自定义步骤，运行后查看实际输出。以下仅展示输入样例。',
                            'Run this custom step to see its output. The preview shows a sample of the inputs.',
                          )}
                        </div>
                      ) : (
                        <h3>{t('处理前 · 最多 8 行', 'Before processing · Up to 8 rows')}</h3>
                      )}
                      <Grid data={pre.before} max={190} />
                      {!pre.unavailable && (
                        <>
                          <h3 className="my-3">
                            {t('截至本步 · 共', 'After this step ·')} {format(pre.rows)}{' '}
                            {t('行', pre.rows === 1 ? 'row' : 'rows')}
                          </h3>
                          <Grid data={pre.sample} max={190} />
                        </>
                      )}
                    </div>
                  )}
                </div>
              )}
              {locked &&
                (idx === i || !n.result || (!terminal && i === steps.length - 1)) &&
                groups[i]?.items.map((o) => {
                  const output = o.output
                  return (
                    <div className="pathOutput" key={o.id}>
                      {groups[i].items.length > 1 && <b>{o.title}</b>}
                      {output &&
                        Object.entries<any>(output.ports).map(([name, table]) => (
                          <details key={name} className="outputPreview">
                            <summary>
                              {name === 'rows' ? t('步骤数据', 'Step output') : name}　
                              {output.before != null &&
                                output.before !== table.rows &&
                                format(output.before) + ' → '}
                              <strong>
                                {format(table.rows)} {t('行', table.rows === 1 ? 'row' : 'rows')}
                              </strong>{' '}
                              · {table.columns.length}{' '}
                              {t('列', table.columns.length === 1 ? 'column' : 'columns')}
                            </summary>
                            <Grid data={table.sample} max={190} />
                            <small>
                              {t('前 8 行', 'First 8 rows')} · {table.columns.join(t('、', ', '))}
                            </small>
                          </details>
                        ))}
                      {output && Object.keys(output.ports).length > 0 && (
                        <div className="row gap-4 mt-2">
                          <button className="link" onClick={() => change(o, 'save')}>
                            {t('保存为项目数据', 'Save as project data')}
                          </button>
                          <button className="link" onClick={() => change(o, 'continue')}>
                            {t('从这里继续', 'Continue from here')} <ArrowRight size={13} />
                          </button>
                        </div>
                      )}
                      {!n.result && output && !output.source_run && (
                        <>
                          {Object.entries(output.metrics).map(([k, v]) => (
                            <div key={k}>
                              {k}　{format(v)}
                            </div>
                          ))}
                          {output.checks.map((x, i) => (
                            <p key={i}>{systemText(x)}</p>
                          ))}
                        </>
                      )}
                      {(n.result || output?.source_run) &&
                        output &&
                        (!completed || i < steps.length - 1) &&
                        (output.tables.length ||
                          output.charts.length ||
                          output.checks?.length ||
                          Object.keys(output.metrics || {}).length) > 0 && (
                          <Evidence output={output} />
                        )}
                    </div>
                  )
                })}
            </div>
          ))}
        </div>
        {completed && (
          <section className="runResults" ref={results}>
            <Evidence
              terminal
              back={() => startOfPlan.current?.scrollIntoView({ block: 'start' })}
            />
          </section>
        )}
        {terminal && (
          <details className="researchInfo">
            <summary>
              {t('分析问题、分析目标与数据来源', 'Question, goals and data sources')}
            </summary>
            <p className="mt-3">{n.question}</p>
            {n.plan_model && (
              <p>
                {n.retained_exploration
                  ? t('本地探索模型', 'Exploration model')
                  : t('方案模型', 'Planning model')}
                　{n.plan_model}
              </p>
            )}
            {n.request_info?.estimated && (
              <p>
                {t('方案输入估算', 'Estimated planning input')}　{format(n.request_info.estimated)}{' '}
                / {format(n.request_info.window)} tokens
              </p>
            )}
            {(n.local_only || n.request_info?.record_scope === 'sample') && (
              <p>
                {t(
                  '后续计算、追问和新分支不会自动附带表格记录。',
                  'Follow-up questions, calculations and new branches do not automatically include table rows.',
                )}
              </p>
            )}
            {n.request_info?.record_scope && (
              <p>
                {t('方案输入', 'Planning input')}　{scopeLabel[n.request_info.record_scope]}　
                {attemptedScope(n.request_info.record_scope, n.request_info.attempted_record_scope)}
              </p>
            )}
            {n.code_model && !n.retained_exploration && (
              <p>
                {t('计算模型', 'Calculation model')}　{n.code_model}
              </p>
            )}
            {n.code_record_scope && (
              <p>
                {t('准备计算时的输入', 'Calculation setup input')}　
                {scopeLabel[n.code_record_scope]}　
                {attemptedScope(n.code_record_scope, n.code_attempted_record_scope)}
              </p>
            )}
            {n.code_repair_record_scope && (
              <p>
                {t('修复错误时的输入', 'Error recovery input')}　
                {scopeLabel[n.code_repair_record_scope]}
              </p>
            )}
            {n.result?.model && !n.retained_exploration && (
              <p>
                {t('解读模型', 'Interpretation model')}　{n.result.model}
              </p>
            )}
            <p>
              {plan.full_name || plan.name} · {plan.focus}
            </p>
            <p>
              {t('数据处理方式', 'Data preparation')}　{plan.cleaning}
            </p>
            <p className="my-3">{n.background || t('未填写背景', 'No background provided')}</p>
            {n.inputs.map((f, i) => (
              <pre key={i}>
                {f.path}　{f.sha}
              </pre>
            ))}
          </details>
        )}
        {!locked && plan.packages.length > 0 && (
          <div className="warning">
            {t('需要额外依赖', 'Additional packages required')}　
            {plan.packages.map((x) => x.name).join(t('、', ', '))}
          </div>
        )}
      </div>
      {saving && (
        <SaveDataset
          item={saving.item}
          close={() => saveItem(null)}
          onReady={saving.action === 'continue' ? (ref) => more('', { ref }) : null}
        />
      )}
      {!active && (
        <div className="stickyActions">
          {!locked && (
            <button className="soft" onClick={discard}>
              {t('取消提案', 'Discard proposal')}
            </button>
          )}
          {!locked && (
            <button className="soft" onClick={save}>
              <Save />
              {t('暂存', 'Save for later')}
            </button>
          )}
          {!terminal && n.ops && (
            <button
              className="soft"
              onClick={() =>
                task(t('导出报告', 'Export report'), async () => {
                  if (await api('export', { id: n.id, name: '分析报告.md', at: selected.at }))
                    notify(t('已导出当前路径', 'Selected path exported'))
                })
              }
            >
              {t('导出到此步', 'Export through this step')}
            </button>
          )}
          {needsReview && terminal ? (
            <button
              className="primary ml-auto"
              onClick={() =>
                more(
                  t(
                    '请结合本次报错检查原方案，解释哪些步骤需要调整，并给出可重新确认的方案。\n',
                    'Review the original plan in light of this error, explain which steps need to change and propose a revised plan for confirmation.\n',
                  ) +
                    (systemText(n.failure_summary) ||
                      t(
                        '请核对上次失败的步骤、数据类型和计算规则。',
                        'Check the failed step, data types and calculation rules.',
                      )),
                )
              }
            >
              {t('调整并重新确认方案', 'Revise and confirm plan')}
            </button>
          ) : (
            <button className="soft" onClick={() => more('')}>
              {t('修改方案', 'Edit plan')}
            </button>
          )}
          {terminal && !needsReview && (
            <button
              className="primary ml-auto"
              disabled={!!showChanges && input.blocked}
              onClick={submit}
            >
              <Play />
              {n.can_repair
                ? t('让 AI 修复并重试', 'Fix with AI and retry')
                : locked
                  ? t('重新运行', 'Rerun')
                  : n.plan.engine === 'local'
                    ? t('用 AI 重新设计', 'Redesign with AI')
                    : t('采纳并运行', 'Approve and run')}
            </button>
          )}
        </div>
      )}
      {editor && <PlanEditor initial={editor} close={() => setEditor(null)} />}
      {modal === 'approve' && (
        <Modal title={t('确认本次运行', 'Confirm run')} close={() => A('')}>
          {plan.packages.map((x) => (
            <div className="kv" key={x.name}>
              <b>{x.name}</b>
              {x.purpose}
            </div>
          ))}
          {plan.packages.length > 0 && (
            <p className="muted my-3">
              {t(
                '确认后将在项目共享环境中更新依赖，后续分析也能使用。优先使用清华 PyPI 镜像，失败时切换到官方源。请核对包名和用途。',
                'These changes apply to future analyses in this project. DataLab tries the TUNA mirror first, then PyPI. Check the package names and purposes.',
              )}
            </p>
          )}
          <div className="end">
            <button
              className="primary"
              onClick={() => {
                A('')
                run(n, plan)
              }}
            >
              {t('确认并运行', 'Confirm and run')}
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
