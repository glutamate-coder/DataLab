import { t, english, systemText, findingText } from './i18n'
import { type SyntheticEvent, useEffect, useState } from 'react'
import { ArrowRight, ChevronRight, GitBranchPlus, Loader2, Square } from 'lucide-react'
import { api, useLab } from './common'

function Finding({ fact }) {
  return (
    <div className="probeFinding">
      <small>
        {fact.id} ·{' '}
        {fact.kind === 'join' && fact.source === '跨表检查'
          ? t('跨表检查', 'Cross-table check')
          : fact.source}{' '}
        {fact.key}
        {fact.rows != null &&
          ' · ' + fact.rows.toLocaleString() + t(' 行', fact.rows === 1 ? ' row' : ' rows')}
        {fact.fields?.length > 0 && ' · ' + fact.fields.join(t('、', ', '))}
      </small>
      <p>{findingText(fact)}</p>
    </div>
  )
}

// A short assistant reply can sit right above the composer. Reveal its first
// calculation on expansion without moving a reader during progress updates.
function reveal(event: SyntheticEvent<HTMLDetailsElement>) {
  const details = event.currentTarget
  if (!details.open || event.target !== details) return
  const thread = details.closest('.thread')
  if (thread && details.getBoundingClientRect().bottom > thread.getBoundingClientRect().bottom)
    details.scrollIntoView({
      block: details.offsetHeight >= thread.clientHeight ? 'start' : 'nearest',
    })
}

// Project overview also has preflight checks, including on older clients with no rounds.
export function ExplorationRecord({
  record,
  pending = false,
  interrupted = false,
  overview = false,
  findings = [],
}: {
  record?: any
  pending?: boolean
  interrupted?: boolean
  overview?: boolean
  findings?: any[]
}) {
  const { p, focus, setP, task, notify } = useLab()
  const rounds = record?.rounds || []
  const computed = rounds.flatMap((round) => round.findings || [])
  if (!rounds.length && !findings.length) return null
  const ids = new Set(computed.map((fact) => fact.id))
  const checks = findings.filter((fact) => !ids.has(fact.id))
  const saved =
    record?.id &&
    p.nodes.find((node) => node.retained_exploration === record.id || node.id === record.saved_run)
  const action =
    !pending && !interrupted && (saved || (record?.id && !!computed.length && !p.readonly))
  const highlight =
    computed[0] ||
    checks.find((f) => f.kind === 'script') ||
    checks.find((f) => f.kind === 'group_missing') ||
    checks.find((f) => f.kind === 'missing' || f.metrics?.flagged) ||
    checks[0]

  const highlightText = findingText(highlight)
  const save = () =>
    task(t('保存为分析分支', 'Saving exploration as a branch'), async () => {
      const state = await api('retainExploration', { instance: p.instance, id: record.id })
      if (state.instance !== p.instance) return
      const branch = state.nodes.find((node) => node.id === state.current)
      setP(state)
      if (branch) focus(branch, 'plan', true)
      notify(t('探索已保存到分析历史', 'Exploration saved in Analysis history'))
    })

  return (
    <section
      className={'localRounds' + (action ? ' withAction' : '')}
      key={record?.id || 'initial'}
    >
      <details
        onToggle={reveal}
        className={overview ? 'findings' : undefined}
        aria-label={
          overview
            ? t('本地初步检查', 'Initial local checks')
            : t('本机探索记录', 'Local exploration')
        }
      >
        <summary>
          <ChevronRight size={14} />
          <b>
            {rounds.length
              ? t(
                  '本机探索 · ' + rounds.length + ' 轮',
                  rounds.length + (rounds.length === 1 ? ' local check' : ' local checks'),
                )
              : t('初步发现', 'Initial findings')}
          </b>
          <span className="truncate" title={highlightText}>
            {highlightText}
          </span>
        </summary>
        <div className="roundList">
          {!!rounds.length && (
            <small className="block">
              {interrupted
                ? t(
                    '探索中断，已显示部分结果。',
                    'Exploration stopped early. Partial results shown.',
                  )
                : pending
                  ? t('探索中，已显示部分结果。', 'Exploring. Partial results shown.')
                  : saved
                    ? t('已保存到分析历史。', 'Saved in Analysis history.')
                    : p.readonly
                      ? t('项目只读，无法保存探索。', 'Read-only project. Checks cannot be saved.')
                      : t(
                          '退出前可保存为分支。',
                          'Save a branch before closing to keep these results.',
                        )}
            </small>
          )}
          {!!record?.references?.length && (
            <div className="probeFinding">
              <b>{t('查阅资料', 'References consulted')}</b>
              {record.references.map((source) => (
                <p key={source.name + '/' + source.part}>
                  {source.name} · {source.location}
                </p>
              ))}
            </div>
          )}
          {rounds.map((round, i) => (
            <section className="probeRound" key={i}>
              <h4>
                {english() ? 'Round ' + (i + 1) : '第 ' + (i + 1) + ' 轮'}
                {round.purpose ? ' · ' + round.purpose : ''}
              </h4>
              {round.findings?.map((fact) => (
                <Finding key={fact.id} fact={fact} />
              ))}
            </section>
          ))}
          {checks.length > 0 && (
            <section className="probeRound">
              {!!rounds.length && <h4>{t('其他初步检查', 'Other initial checks')}</h4>}
              {checks.map((fact) => (
                <Finding key={fact.id} fact={fact} />
              ))}
            </section>
          )}
        </div>
      </details>
      {action && (
        <button
          className="link probeAction"
          title={
            saved
              ? t('查看已保存的分析分支', 'View saved branch')
              : t('将已完成的探索保存为分析分支', 'Save this exploration as an analysis branch')
          }
          onClick={() => (saved ? focus(saved) : save())}
        >
          {saved ? (
            <>
              <ArrowRight size={14} /> {t('查看分支', 'View branch')}
            </>
          ) : (
            <>
              <GitBranchPlus size={14} /> {t('保存为分支', 'Save branch')}
            </>
          )}
        </button>
      )}
    </section>
  )
}

// The parent keeps the request ID in the step's in-memory chat draft. Navigating away
// detaches this viewer only. Returning to that step resumes polling the same request.
export function ChatProgress({ request, onCancel, exploration }) {
  const requestId = request.id
  const [progress, set] = useState<any>()
  useEffect(() => {
    if (!request.at || request.cancelling || request.accepted) return
    let live = true
    let timer: number
    const poll = async () => {
      try {
        const next = await api('chatProgress', { request_id: requestId })
        if (live && next) set(next)
      } catch {
        // The chat request itself reports errors, including those before registration.
      } finally {
        if (live) timer = window.setTimeout(poll, 550)
      }
    }
    poll()
    return () => {
      live = false
      window.clearTimeout(timer)
    }
  }, [requestId, request.at, request.cancelling, request.accepted])
  const cancelling = request.cancelling || progress?.cancelled || exploration?.cancelling
  return (
    <section className="chatProgress">
      <div className="row gap-2">
        <Loader2 size={15} className="animate-spin shrink-0 accent" />
        <span role="status">
          {cancelling
            ? t('正在取消…', 'Cancelling…')
            : request.accepted
              ? t('正在加载回复…', 'Loading reply…')
              : systemText(progress?.stage || exploration?.stage) ||
                t('正在准备回复…', 'Preparing a reply…')}
        </span>
        <button
          className="link ml-auto shrink-0"
          disabled={!!cancelling || request.accepted}
          onClick={onCancel}
        >
          <Square size={11} />
          {t('取消', 'Cancel')}
        </button>
      </div>
      {request.cancelError && (
        <p className="warning" role="alert">
          {systemText(request.cancelError)}
        </p>
      )}
      {!cancelling && <ExplorationRecord record={progress?.exploration} pending />}
    </section>
  )
}
