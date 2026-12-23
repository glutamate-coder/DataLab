import { useEffect, useState } from 'react'
import { api, useLab } from './common'
import { t } from './i18n'
import { checkCandidate, type Review } from './plotReview'

type Ref = { instance: string; id: string; source_run: string; index: number; base: number }
const refKey = ({ instance, id, source_run, index, base }: Ref) =>
  JSON.stringify([instance, id, source_run, index, base])
const runs = new Set<string>()
const redraws = new Set<string>()
type State = 'pending' | 'failed' | 'retained' | 'saved'
const attempts = new Map<string, Promise<State>>()

// Opening an existing project never opts its figures into model calls.
export function newRun(instance: string, id: string) {
  runs.add(JSON.stringify([instance, id]))
}
export function newRedraw(ref: Ref) {
  redraws.add(refKey(ref))
}

async function repair(
  ref: Ref,
  review: Review,
  manual: boolean,
  matches,
  setP,
): Promise<State> {
  let token = ''
  try {
    const reply = await api('repairChart', {
      ...ref,
      width: review.width,
      height: review.height,
      issues: review.issues,
      manual,
    })
    token = reply.token
    const Plot = (await import('plotly.js-dist-min')).default
    if (!(await checkCandidate(Plot, reply.chart, review, matches))) return 'retained'
    const next = await api('acceptChartRepair', { instance: ref.instance, token })
    token = ''
    setP((prev) =>
      prev?.instance === next.instance && prev.paths.revision <= next.paths.revision
        ? next
        : prev,
    )
    return 'saved'
  } catch {
    return 'failed'
  } finally {
    if (token) void api('discardChartRepair', { instance: ref.instance, token }).catch(() => {})
  }
}

export function LayoutStatus({ review, source, index, base, latest, automatic, matches }) {
  const { p, n, cfg, setP, drawing, activities } = useLab()
  const ref = { instance: p.instance, id: n.id, source_run: source, index, base }
  const key = refKey(ref)
  const eligible = cfg.enabled && latest && !automatic && n.status === 'done' && !drawing
  const fresh =
    (base === 0 && n.id === source && runs.has(JSON.stringify([p.instance, n.id]))) ||
    redraws.has(key)
  const [progress, update] = useState<{ key: string; state: State }>()
  const state = progress?.key === key ? progress.state : null
  const [requested, request] = useState('')
  useEffect(() => {
    if (!review?.remaining || review.limited || !eligible) return
    if (!fresh && requested !== key && !attempts.has(key)) return
    let live = true
    if (!attempts.has(key)) {
      attempts.set(
        key,
        activities.run(
          {
            kind: 'layout',
            target: key,
            id: n.id,
            quiet: true,
            title: t('调整图表排版', 'Adjust chart layout') + ' · ' + (index + 1),
            result: (state) => ({
              status: state === 'saved' ? 'done' : state === 'retained' ? 'skipped' : 'failed',
            }),
          },
          () => repair(ref, review, !fresh, matches, setP),
        ),
      )
    }
    update({ key, state: 'pending' })
    attempts.get(key)!.then((result) => {
      if (live) update({ key, state: result })
    })
    return () => {
      live = false
    }
  }, [key, review, eligible, fresh, requested])
  if (!review || (!review.remaining && !review.limited) || state === 'saved') return null
  return (
    <div role="status" className="row gap-2 flex-wrap muted text-xs mt-1">
      {state === 'pending'
        ? t(
            'AI 正在调整排版，原图仍可查看。',
            'AI is adjusting the layout. The current chart remains available.',
          )
        : state === 'failed'
          ? t(
              'AI 未能完成排版调整，已保留原图。',
              'AI layout adjustment failed. The original chart is preserved.',
            )
          : state === 'retained'
            ? t(
                '调整后仍有重叠，已保留原图。',
                'The adjusted chart still overlapped. The original is preserved.',
              )
            : review.limited
              ? t(
                  '图形元素较多，仅检查了部分排版。',
                  'Only part of this dense chart could be checked.',
                )
              : t(
                  '部分文字可能重叠或越界，可放大查看。',
                  'Some labels may overlap or be clipped. Try enlarging the chart.',
                )}
      {!state && !fresh && eligible && !review.limited && (
        <button className="link" onClick={() => request(key)}>
          {t('让 AI 调整排版', 'Ask AI to adjust layout')}
        </button>
      )}
    </div>
  )
}
