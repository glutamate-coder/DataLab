import { t, english, systemText } from './i18n'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { OutputPicker } from './SaveDataset'
import { ExplorationRecord } from './Exploration'
import {
  Activity,
  ArrowRight,
  Plus,
  Square,
  Loader2,
  CheckCircle2,
  AlertCircle,
} from 'lucide-react'
import { api, useLab, Modal, filename, statuses } from './common'

function explorationKey(p, cfg) {
  if (!p) return ''
  return JSON.stringify([
    p.root,
    p.selected,
    p.background.at(-1),
    p.dictionary,
    p.project_facts,
    p.files
      .filter((f) => p.selected.some((s) => s.path === f.path))
      .map((f) => [f.path, f.mtime, f.size]),
    cfg.enabled,
    cfg.model,
    cfg.url,
    cfg.scope,
    cfg.documents,
    cfg.document_images,
  ])
}

export function useExploration(p, cfg, progress, notify) {
  const root = p?.root
  const key = explorationKey(p, cfg)
  const [saved, set] = useState<Record<string, any>>({})
  const current = saved[root]
  // Keep a submitted topic cancellable even if inputs or model settings change.
  // Its suggestions are still shown only when the original inputs match.
  const state = current?.key === key || (current?.pending && current.onFinish) ? current : {}
  const generation = useRef(0)
  const finish = (attempt, result) => {
    const restored = attempt.previous && result.status !== 'done'
    const next = restored
      ? { ...attempt.previous, error: result.error }
      : {
          ...attempt,
          ...result,
          pending: false,
          onFinish: undefined,
          registration: undefined,
          previous: undefined,
          fromAssistant: attempt.fromAssistant && (result.status === 'done' || !attempt.onFinish),
        }
    set((prev) =>
      prev[root]?.request !== attempt.request || !prev[root]?.pending
        ? prev
        : { ...prev, [root]: next },
    )
    attempt.onFinish?.(result)
    return restored
  }
  const explore = async (direction = '', fromAssistant = false, onFinish?: (result) => void) => {
    if (state.pending) return false
    const previous = state.items?.length
      ? {
          ...state,
          error: '',
          previous: undefined,
        }
      : undefined
    const request = ++generation.current
    const registration = api('explore', {
      instance: p.instance,
      direction: direction.trim(),
      from_assistant: fromAssistant,
      previous: (state.items || []).map((item) => item.question),
    })
    const attempt = {
      key,
      request,
      direction: direction.trim(),
      fromAssistant,
      registration,
      onFinish,
      previous,
    }
    set((prev) => ({ ...prev, [root]: { ...attempt, pending: true } }))
    try {
      const { task_id } = await registration
      set((prev) =>
        prev[root]?.request !== request || !prev[root]?.pending
          ? prev
          : { ...prev, [root]: { ...attempt, task_id, pending: true } },
      )
      return true
    } catch (e: any) {
      finish(attempt, { status: 'failed', error: e.message })
      return false
    }
  }
  const cancelAssistant = async () => {
    // The user can press Cancel before the bridge has assigned a task ID.
    const { task_id } = await state.registration
    if (await window.pywebview.api.cancel(task_id)) finish(state, { status: 'cancelled' })
  }
  const matches = (job) => job.exploring && job.root === root && job.task_id === state.task_id
  const active = state.pending && progress.jobs.find(matches)
  const done = state.pending && progress.finished.find(matches)
  useEffect(() => {
    if (state.onFinish && active?.cancelling) {
      finish(state, { status: 'cancelled' })
      return
    }
    if (!done) return
    // A failed refresh must keep the previous task id together with its evidence.
    const restored = finish(state, done)
    if (state.key !== key) return
    if (done.status === 'done')
      notify(
        done.items.length
          ? t(
              '已推荐 ' + done.items.length + ' 个问题',
              done.items.length +
                (done.items.length === 1 ? ' suggestion ready.' : ' suggestions ready.'),
            )
          : t('本地初步检查已完成', 'Initial local checks complete.'),
      )
    if (done.status === 'failed')
      notify(
        restored
          ? t(
              '探索未完成，已保留上一批建议',
              'Exploration incomplete. Previous suggestions are still available.',
            )
          : t(
              '探索未完成，可在项目概览重试',
              'Exploration incomplete. Retry in Project overview.',
            ),
      )
  }, [done, active?.cancelling])
  return {
    ...state,
    findings: active?.findings?.length ? active.findings : state.findings,
    stage: active?.stage,
    cancelling: !!active?.cancelling,
    exploration: active?.exploration || state.exploration,
    key,
    explore,
    cancelAssistant,
    hasTask: (job, project = p) => {
      const latest = saved[job.root]
      if (!latest || latest.task_id !== job.task_id) return false
      return job.root === project?.root
        ? latest.key === explorationKey(project, cfg)
        : cfg.recent.includes(job.root)
    },
  }
}

export function duration(s: number) {
  if (s < 1) return t('不到 1 秒', 'Less than 1 s')
  const secs = Math.ceil(s)
  if (secs < 60) return secs + t(' 秒', ' s')
  return (
    Math.floor(secs / 60) +
    t(' 分', ' min') +
    (secs % 60 ? ' ' + (secs % 60) + t(' 秒', ' s') : '')
  )
}

export function EnvironmentProgress({ progress, project }) {
  const rows = progress.preparation_instance === project?.instance && progress.preparations
  if (!rows?.length) return null
  const steps = [
    t('检查环境', 'Checking environment'),
    t('解析依赖', 'Resolving dependencies'),
    t('准备安装包', 'Preparing packages'),
    t('安装与校验', 'Installing and verifying'),
  ]
  return (
    <div className="environmentProgress">
      {rows.map((row) => {
        const title = row.extras.length
          ? t('额外依赖', 'Extra packages') + ' · ' + row.extras.join(', ')
          : t('项目环境', 'Project environment')
        const source = row.source === 'mirror'
          ? t('清华镜像', 'TUNA mirror')
          : row.source === 'official'
            ? t('已切换至官方源', 'Switched to PyPI')
            : ''
        const detail = row.package
          ? t('正在下载 ', 'Downloading ') + row.package
          : steps[row.step - 1]
        const label = [title, detail, source].filter(Boolean).join(' · ')
        return (
          <div key={row.extras.join(',')} className="environmentRow">
            <div className="row gap-2 min-w-0">
              <Loader2 className="animate-spin shrink-0" size={15} />
              <strong className="truncate" title={title}>{title}</strong>
              <span className="truncate" title={label}>
                {row.step}/{steps.length} · {detail}
              </span>
              {source && <span className="shrink-0">{source}</span>}
            </div>
            <span className="environmentTime">
              <strong>{row.percent}%</strong>
              {t('已用 ', 'Elapsed ') + duration(row.elapsed)}
              {' · '}
              {row.remaining == null
                ? t('正在重新估算…', 'Re-estimating…')
                : t('预计还需约 ', 'About ') + duration(row.remaining) + t('', ' left')}
            </span>
            <div
              className="track"
              role="progressbar"
              aria-label={label}
              aria-valuenow={row.percent}
              aria-valuetext={detail + ' · ' + row.percent + '%'}
            >
              <i style={{ width: row.percent + '%' }} />
            </div>
          </div>
        )
      })}
    </div>
  )
}

function installStage(row) {
  if (row.package) return t('正在下载 ', 'Downloading ') + row.package
  const [first, ...others] = row.extras
  if (!first) return t('正在准备项目环境', 'Preparing project environment')
  const library = first + (others.length ? t(' 等 ' + row.extras.length + ' 个库', ' +' + others.length) : '')
  if (row.step < 3) return t('准备安装 ', 'Preparing to install ') + library
  return (row.step === 4 ? t('正在校验 ', 'Verifying ') : t('正在安装 ', 'Installing ')) + library
}

export function RunProgress({ job }) {
  const setup = !job.cancelling && job.preparation
  const stage = setup ? installStage(setup) : systemText(job.stage)
  const timed = !setup && job.elapsed != null
  const over = timed && job.remaining == null
  const percent = setup
    ? setup.percent
    : timed && !over
      ? Math.min(99, (job.elapsed / job.estimate) * 100)
      : undefined
  return (
    <div className="jobProgress">
      <div className="row spread gap-2">
        <span className="row gap-2 min-w-0">
          <Loader2 className="animate-spin" size={14} />
          {setup ? <span className="truncate" title={stage}>{stage}</span> : stage}
        </span>
        {setup ? (
          <small className="shrink-0">
            {percent}%
            {setup.remaining != null && (
              <span className="installEta">
                {' · ' + t('还需约 ', 'About ') + duration(setup.remaining) + t('', ' left')}
              </span>
            )}
          </small>
        ) : job.planning ? null : timed ? (
          <span className="eta">
            {over
              ? t('已超出预估，仍在计算', 'Taking longer than expected')
              : t('预计还需约 ', 'Estimated time left ') + duration(job.remaining)}
          </span>
        ) : job.seconds > 0 ? (
          <small>
            {t('已计算', 'Computing for')} {duration(job.seconds)}
          </small>
        ) : (
          <small>{t('尚未开始计算', 'Calculation has not started')}</small>
        )}
      </div>
      <div
        role="progressbar"
        aria-label={stage}
        aria-valuenow={percent == null ? undefined : Math.round(percent)}
        aria-valuetext={
          setup ? stage + ' · ' + percent + '%' : timed ? t('已计算 ', 'Computing for ') + duration(job.elapsed) : stage
        }
        className={'track ' + (percent == null ? 'moving' : '')}
      >
        <i style={percent == null ? undefined : { width: percent + '%' }} />
      </div>
      {timed && (
        <div className="row spread">
          <small>
            {t('已计算', 'Computing for')} {duration(job.elapsed)}
          </small>
          <small>
            {systemText(job.source)} {t('· 预计共', '· Estimated total')}{' '}
            {duration(job.estimate)}
          </small>
        </div>
      )}
    </div>
  )
}

export function ActiveRun({ job }) {
  const { start, setModal, cancelRun } = useLab()
  return (
    <section className="activeRun">
      {job ? (
        <>
          <RunProgress job={job} />
          <ExplorationRecord record={job.exploration} pending />
        </>
      ) : (
        <div className="row gap-2">
          <Loader2 size={15} className="animate-spin" />
          {t('同步运行状态…', 'Syncing run status…')}
        </div>
      )}
      <div className="row spread gap-3 mt-4">
        <button className="link" onClick={start}>
          <Plus />
          {t('继续提问', 'Ask another question')}
        </button>
        <div className="row gap-3">
          {!job?.planning && (
            <button className="link" onClick={() => setModal('logs')}>
              {t('运行记录', 'Run log')}
            </button>
          )}
          {job && (
            <button
              className="cancelButton"
              disabled={job.cancelling}
              onClick={() => cancelRun(job.task_id)}
            >
              <Square size={11} />
              {t('取消本次', 'Cancel')}
            </button>
          )}
        </div>
      </div>
    </section>
  )
}

export function StageOutline() {
  const { n, p, draft, focus } = useLab()
  const road = n.roadmap
  const [ref, select] = useState<any>()
  const [choose, show] = useState(false)
  useEffect(() => {
    show(false)
    select(undefined)
  }, [n.id])
  if (!road) return null
  const last = n.ops?.at(-1)
  const output = last && n.evidence?.[last.id]
  const hasTable = !!Object.keys(output?.ports || {}).length
  const current = road.stages[road.index]
  const next = p.nodes.find((x) => x.stage_parent === n.id)
  const initial = n.status === 'outlined'
  return (
    <section className="roadmap">
      <details open={initial}>
        <summary>
          {t('第', 'Stage')} {road.index + 1} / {road.stages.length}
          {t(' 阶段　', ' · ')}
          {current.title}
        </summary>
        {road.goal && <p className="muted mt-2">{road.goal}</p>}
        {road.stages.map((s, i) => {
          const entry = road.completed[i]
          const prev = entry && p.nodes.find((x) => x.id === entry.run_id)
          return (
            <div key={i} className={'stageRow ' + (i === road.index ? 'selectedStage' : '')}>
              <small>
                {i < road.index || (i === road.index && n.status === 'done')
                  ? t('已完成', 'Done')
                  : i === road.index
                    ? t('当前', 'Current')
                    : t('待细化', 'To plan')}
              </small>
              <div>
                <b>{s.title}</b>
                <p>{entry?.answer || s.goal}</p>
                {prev && (
                  <button className="link" onClick={() => focus(prev)}>
                    {t('查看该阶段', 'View stage')}
                  </button>
                )}
              </div>
            </div>
          )
        })}
      </details>
      {initial && (
        <button
          className="primary mt-3"
          onClick={() => draft({ resume: n.id, instance: p.instance })}
        >
          {t('细化第一阶段', 'Plan the first stage')}
        </button>
      )}
      {n.status === 'done' && road.index + 1 < road.stages.length && (
        <button
          className="outline mt-3"
          onClick={() =>
            next
              ? focus(next)
              : hasTable
                ? show(true)
                : draft({ advance: n.id, instance: p.instance })
          }
        >
          {next
            ? t('查看下一阶段', 'View next stage')
            : t('根据结果细化下一阶段', 'Plan the next stage')}
        </button>
      )}
      {choose && (
        <Modal
          title={t('确认下一阶段的输入', 'Confirm inputs for the next stage')}
          close={() => show(false)}
        >
          <p>
            {t('沿用「', 'Use the output table from “')}
            {last.title}
            {t('」输出的中间表和本阶段结果。', '” and the results from this stage.')}
          </p>
          <OutputPicker item={{ ...last, output }} run={n} onResolved={select} />
          <div className="end mt-4">
            <button
              className="primary"
              disabled={!ref}
              onClick={() => {
                show(false)
                draft({ advance: n.id, port: ref.port, instance: p.instance })
              }}
            >
              {t('沿用此表，细化下一阶段', 'Use this table and plan the next stage')}
            </button>
          </div>
        </Modal>
      )}
    </section>
  )
}

export function PreparingPlan() {
  const {
    n,
    p,
    progress,
    draft,
    start,
    task,
    setP,
    focus,
    clarificationDraft,
    saveClarification,
  } = useLab()
  const restore = n.backup && (
    <button
      className="link ml-4"
      onClick={() =>
        task(t('恢复原草稿', 'Restoring original draft'), async () => {
          const state = await api('discard', { id: n.id, instance: p.instance })
          setP(state)
          focus(state.nodes.find((x) => x.id === n.id))
        })
      }
    >
      {t('放弃修改，恢复原草稿', 'Discard changes and restore original draft')}
    </button>
  )
  const job = progress.jobs.find((x) => x.id === n.id && x.root === p.root)
  const prompt = n.clarification
  const { answer = '' } = clarificationDraft
  if (n.status === 'outlined')
    return (
      <div className="page reading">
        <div className="eyebrow mb-2">{t('整体分析思路', 'Analysis outline')}</div>
        <h2>{n.question}</h2>
        <ExplorationRecord record={n.exploration} />
        <StageOutline />
        {restore}
        <p className="muted mt-3">
          {t(
            '根据结果逐步细化，各阶段采纳后运行。',
            'Results guide later stages. Each stage runs after approval.',
          )}
        </p>
      </div>
    )
  if (prompt && n.status === 'waiting') {
    return (
      <div className="page reading">
        <div className="eyebrow mb-3">
          {t('需要你确认 · 仅此分析暂停', 'Confirmation needed · Only this analysis is paused')}
        </div>
        <h2>{prompt.question}</h2>
        <p className="muted my-3">{prompt.impact}</p>
        <ExplorationRecord record={n.exploration} />
        <div className="row flex-wrap gap-2 mb-3">
          {prompt.options.map((x, i) => (
            <button className="outline" key={i} onClick={() => saveClarification(x)}>
              {x}
            </button>
          ))}
        </div>
        <textarea
          className="w-full"
          rows={3}
          value={answer}
          placeholder={t('填写或修改答案', 'Enter or edit your answer')}
          onChange={(e) => saveClarification(e.target.value)}
        />
        <p className="muted my-3">
          {t('回答仅用于当前分析分支。', 'Your answer applies only to this branch.')}
        </p>
        <button
          className="primary"
          disabled={!answer.trim()}
          onClick={() =>
            draft({
              resume: n.id,
              token: prompt.token,
              answer,
              instance: p.instance,
            })
          }
        >
          {t('确认并继续', 'Confirm and continue')}
        </button>
        <button className="link ml-4" onClick={start}>
          {t('稍后再答', 'Answer later')}
        </button>
        {restore}
      </div>
    )
  }
  return (
    <div className="page reading">
      <p className="intro mb-5">{n.question}</p>
      {n.status === 'planning' ? (
        <>
          <ActiveRun job={job} />
          <p className="muted">
            {t(
              '可继续提问。方案生成后可在分析历史中查看，采纳后运行。',
              'Keep asking questions. Review the plan in Analysis history and approve it to run.',
            )}
          </p>
        </>
      ) : (
        <>
          <div className="warning">
            {systemText(n.error) || t('方案设计已取消', 'Planning cancelled.')}
          </div>
          <ExplorationRecord record={n.exploration} interrupted />
          <div className="row gap-3">
            <button
              className="primary"
              onClick={() => draft({ resume: n.id, instance: p.instance })}
            >
              {t('重新生成方案', 'Regenerate plan')}
            </button>
            <button className="link" onClick={start}>
              {t('提出新问题', 'Ask a new question')}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
// Calls which do not create analysis nodes still belong to the app, even when
// their originating page is unmounted. Keep their results out of the history tree.
export function useAIJobs(p, cfg, drafts, notify) {
  const [entries, update] = useState<any[]>([])
  const active = useRef(new Map<string, Promise<any>>())
  const current = useRef<any>()
  current.current = { p, cfg, drafts }
  const key = (kind, target = '') => JSON.stringify([p?.root, kind, target])
  const find = (kind, target = '') => entries.find((x) => x.key === key(kind, target))
  const dismiss = (job) => update((list) => list.filter((x) => x !== job))

  function run(spec, work) {
    const id = key(spec.kind, spec.target)
    const existing = active.current.get(id)
    if (existing) return existing
    const { result, ...labels } = spec
    const job = {
      ...labels,
      root: p?.root,
      key: id,
      task_id: id,
      status: 'running',
      started: Date.now(),
      activity: true,
    }
    update((items) => [job, ...items.filter((x) => x.key !== id)])
    const finish = (details) => {
      active.current.delete(id)
      const done = { ...job, ...details, seconds: (Date.now() - job.started) / 1000 }
      update((items) => {
        const others = items.filter((x) => x !== job)
        if (job.transient) return others
        const recent = [done, ...others.filter((x) => x.status !== 'running')]
        // Keep unclaimed background drafts even after other tasks finish.
        return [
          ...others.filter((x) => x.status === 'running'),
          ...recent.filter((x, i) => i < 15 || x.pendingDraft),
        ]
      })
      if (!job.quiet && !job.transient) notify(job.title + ' · ' + statuses[done.status])
    }
    const task = Promise.resolve()
      .then(work)
      .then((value) => {
        finish({ status: 'done', ...result?.(value) })
        return value
      })
      .catch((reason) => {
        finish({ status: 'failed', error: reason?.message || String(reason) })
        throw reason
      })
    active.current.set(id, task)
    return task
  }

  const background = find('background')
  const organize = () => {
    if (!p || background?.pendingDraft) return
    const draft = drafts.backgroundText
    const basis = explorationKey(p, cfg)
    return run(
      {
        kind: 'background',
        title: t('整理项目背景', 'Organize project background'),
        result: (text) => {
          const latest = current.current
          if (
            latest.p?.instance === p.instance &&
            explorationKey(latest.p, latest.cfg) === basis &&
            latest.drafts.backgroundText === draft
          ) {
            latest.drafts.tidyBackground(text)
            return {}
          }
          return { pendingDraft: text }
        },
      },
      () => api('background', { draft, instance: p.instance }),
    ).catch(() => {})
  }
  return {
    entries,
    run,
    find,
    dismiss,
    background,
    organize,
    currentProject: () => current.current.p,
  }
}

export function TaskList() {
  const {
    progress,
    modal,
    setModal,
    focus,
    p,
    open,
    cancelRun,
    exploration,
    overview,
    setError,
    activities,
    setView,
    setCompare,
    openComparison,
  } = useLab()
  const jobs = progress.jobs || []
  const live = activities.entries.filter((j) => j.status === 'running')
  const recent = activities.entries.filter((j) => j.status !== 'running')
  const count = jobs.length + live.length
  const [, tick] = useState(0)
  useEffect(() => {
    if (!live.length || modal !== 'tasks') return
    const timer = window.setInterval(() => tick((value) => value + 1), 1000)
    return () => window.clearInterval(timer)
  }, [live.length, modal])
  const jobLabel = (job) => {
    if (job.activity) return job.root ? filename(job.root) : t('设置', 'Settings')
    if (job.root !== p?.root) return filename(job.root)
    return job.exploring
      ? t('项目概览', 'Project overview')
      : p.question_numbers[job.qid] || p.name
  }
  const finished = (progress.finished || [])
    .filter((j) =>
      j.exploring
        ? exploration.hasTask(j)
        : j.root !== p?.root || p.nodes.some((v) => v.id === j.id),
    )
    .slice(-10)
    .reverse()
  const done = [...recent, ...finished]
  const goto = async (job) => {
    if (job.activity && ['ping', 'provider', 'window'].includes(job.kind)) {
      setModal('settings')
      return
    }
    const proj = p?.root === job.root ? p : await open({ recent: job.root })
    if (!proj) return
    if (job.activity) {
      setModal('')
      if (job.kind === 'background') {
        setView('background')
        return
      }
      if (job.kind === 'comparison') {
        if (job.selections.some((at) => !proj.nodes.some((v) => v.id === at.run_id))) {
          setError(t('所选分支已移除。', 'A selected branch was removed.'))
          return
        }
        setCompare(job.selections)
        openComparison()
        return
      }
      if (!proj.nodes.some((v) => v.id === job.id)) {
        setError(t('分析已移除。', 'This analysis was removed.'))
        return
      }
    }
    if (job.exploring) {
      overview()
      if (!exploration.hasTask(job, proj))
        setError(
          t(
            '项目输入或模型设置已变更，请重新探索。',
            'Project inputs or model settings have changed. Run exploration again.',
          ),
        )
      setModal('')
      return
    }
    const node = proj?.nodes.find((x) => x.id === job.id)
    if (node) focus(node)
    setModal('')
  }
  if (!count && !done.length) return null
  return (
    <>
      <button
        aria-live="polite"
        title={live.map((j) => j.title).join(' · ')}
        className={'taskButton ' + (count ? 'live' : '')}
        onClick={() => setModal('tasks')}
      >
        <Activity size={16} />
        {count ? count + t(' 项运行中', ' running') : t('任务记录', 'Task history')}
      </button>
      {modal === 'tasks' &&
        createPortal(
          <Modal title={t('后台任务', 'Background tasks')} close={() => setModal('')}>
            {live.map((j) => (
              <article key={j.task_id} className="taskEntry">
                <button className="taskName" onClick={() => goto(j)}>
                  <Loader2 className="animate-spin" size={15} />
                  <b>
                    {jobLabel(j)} · {j.title}
                  </b>
                  <ArrowRight size={14} />
                </button>
                <small className="block mt-1">
                  {t('进行中', 'In progress')} · {duration((Date.now() - j.started) / 1000)}
                </small>
              </article>
            ))}
            {jobs.map((j) => (
              <article className="taskEntry" key={j.task_id}>
                <div className="row spread gap-2">
                  <button
                    className="taskName"
                    disabled={j.exploring && !exploration.hasTask(j)}
                    onClick={() => goto(j)}
                  >
                    <b>
                      {jobLabel(j)} ·{' '}
                      {j.exploring || j.planning ? systemText(j.title) : j.title}
                      {j.serial > 1
                        ? english()
                          ? ' · Run ' + j.serial
                          : ' · 第 ' + j.serial + ' 次'
                        : ''}
                    </b>
                    <ArrowRight size={14} />
                  </button>
                  <button
                    className="cancelButton"
                    disabled={j.cancelling}
                    onClick={() => cancelRun(j.task_id)}
                  >
                    <Square size={11} />
                    {t('取消本次', 'Cancel')}
                  </button>
                </div>
                <small>{filename(j.root)}</small>
                <RunProgress job={j} />
              </article>
            ))}
            {jobs.some((job) => job.elapsed != null) && (
              <p className="muted mb-5">
                {t('计算用时不含环境准备时间。', 'Calculation times exclude environment setup.')}
              </p>
            )}
            {!!done.length && <h3>{t('最近完成的任务', 'Recently finished')}</h3>}
            {done.map((j) => (
              <button
                key={j.task_id}
                className="finishedRow"
                onClick={() => goto(j)}
                title={j.error || j.title}
              >
                {['done', 'pending'].includes(j.status) ? (
                  <CheckCircle2 size={16} />
                ) : (
                  <AlertCircle size={16} />
                )}
                <span className="truncate">
                  {jobLabel(j)} · {j.exploring || j.planning ? systemText(j.title) : j.title}
                  {j.serial > 1
                    ? english()
                      ? ' · Run ' + j.serial
                      : ' · 第 ' + j.serial + ' 次'
                    : ''}
                </span>
                <small className="ml-auto">
                  {j.pendingDraft ? t('待查看', 'Review') : statuses[j.status]}
                  {j.seconds > 0 ? ' · ' + duration(j.seconds) : ''}
                </small>
                <ArrowRight size={13} />
              </button>
            ))}
          </Modal>,
          document.body,
        )}
    </>
  )
}
