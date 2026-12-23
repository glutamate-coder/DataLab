import { t, english, systemText } from './i18n'
import { useState, useEffect, useRef } from 'react'
import { duration } from './jobs'
import { installBarHover } from './barLabels'
import { figureSize } from './chartLayout'
import { exportPlot, plotLayout, plotOptions, reviewPlot, type Review } from './plotReview'
import { LayoutStatus, newRedraw } from './LayoutStatus'
import {
  ArrowRight,
  FolderOpen,
  Download,
  Quote,
  Star,
  Info,
  SquarePen,
  Maximize2,
  X,
} from 'lucide-react'
import { api, useLab, Grid, format, metricLabel, Md, Empty, Modal, Field } from './common'

function versionsFor(node, source, index) {
  return (node.variants || []).filter(
    (v) => v.source_run === source && v.index === index && v.chart,
  )
}

export function RedrawDialog({ target, close }) {
  const { p, n, cfg, setModal, setP, notify, drawing, activities, draftFile } = useLab()
  const [typed, setTyped] = useState<Record<string, string>>({})
  const options = (n.result?.charts || []).map((chart, index) => ({
    index,
    source: n.id,
    title: chart.title,
  }))
  for (const output of Object.values<any>(n.evidence || {})) {
    if (!output.source_run) continue
    const source = output.source_run
    const origin = p.nodes.find((x) => x.id === source) || p.sources?.[source]
    for (const index of output.charts) {
      const chart = origin?.result?.charts[index]
      if (chart) options.push({ index, source, title: chart.title })
    }
  }
  const focused = n.evidence?.[target.at?.op_id]
  const [selected, select] = useState(() => {
    if (target.source)
      return options.findIndex((o) => o.source === target.source && o.index === target.index)
    const quoted = options.findIndex((o) => target.request?.includes(o.title))
    if (quoted >= 0) return quoted
    const focus = options.findIndex(
      (o) => o.source === (focused?.source_run || n.id) && focused?.charts.includes(o.index),
    )
    return Math.max(0, focus)
  })
  const option = options[selected]
  const versions = option ? versionsFor(n, option.source, option.index) : []
  const base = target.base ?? versions.length
  const slot = JSON.stringify([
    'redraw',
    n.id,
    JSON.stringify([option?.source, option?.index, base]),
  ])
  const prior = draftFile?.entries[slot]
  const request = typed[slot] ?? prior?.text ?? target.request ?? ''
  const keep = (text: string, pending = false) => {
    if (!option) return
    draftFile?.edit(
      slot,
      text ? { text, source: option.source, index: option.index, base, pending } : null,
    )
  }
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.isComposing && !document.querySelector('.error')) close()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [close])
  const submit = async () => {
    if (!option || !request.trim() || drawing) return
    if (!cfg.enabled) {
      close()
      setModal('settings')
      return
    }
    keep(request, true)
    const args = {
      instance: p.instance,
      id: n.id,
      source_run: option.source,
      index: option.index,
      base,
      request: request.trim(),
    }
    close()
    try {
      await activities.run(
        {
          kind: 'redraw',
          id: args.id,
          source_run: args.source_run,
          index: args.index,
          target: [args.id, args.source_run, args.index],
          title: t('重绘图表', 'Redraw chart') + ' · ' + option.title,
          quiet: true,
        },
        async () => {
          const saved = await api('redraw', args)
          if (draftFile?.entries[slot]?.pending) keep('')
          newRedraw({ ...args, base: saved?.version_number ?? base + 1 })
          if (activities.currentProject()?.instance === p.instance) {
            const next = await api('state', { instance: p.instance }).catch(() => null)
            if (next)
              setP((prev) =>
                prev?.instance === next.instance && prev.paths.revision <= next.paths.revision
                  ? next
                  : prev,
              )
          }
        },
      )
      notify(
        t(
          '已保存新版图表，可随时切回原图',
          'Chart saved. You can switch back to the original.',
        ),
      )
    } catch (e: any) {
      if (draftFile?.entries[slot]?.pending) keep(request)
      notify(
        (systemText(e.message) || t('重绘未完成。', 'Chart update failed.')) +
          t(
            ' 已保留原图和修改要求。',
            ' The original chart and your instructions are preserved.',
          ),
      )
    }
  }
  return (
    <Modal title={t('重新绘图', 'Redraw chart')} close={close}>
      {option ? (
        <>
          {!target.source && options.length > 1 ? (
            <select
              aria-label={t('要修改的图表', 'Chart to edit')}
              value={selected}
              onChange={(e) => select(Number(e.target.value))}
            >
              {options.map((o, i) => (
                <option key={i} value={i}>
                  {i + 1}　{o.title}
                </option>
              ))}
            </select>
          ) : (
            <h3>{versions[base - 1]?.chart.title || option.title}</h3>
          )}
          <p className="muted mt-2 mb-4">
            {t(
              '使用现有结果重绘，原图保留。',
              'Redraw from existing results and keep the original chart.',
            )}
          </p>
          <Field label={t('希望怎样修改这张图？', 'What would you like to change?')}>
            <textarea
              rows={4}
              autoFocus
              value={request}
              onChange={(e) => {
                setTyped({ ...typed, [slot]: e.target.value })
                keep(e.target.value)
              }}
              placeholder={t('图形、配色、标注等…', 'Chart type, colors, labels…')}
            />
          </Field>
          {prior && (
            <p className="muted mt-2">
              {draftFile?.local && !draftFile.error
                ? t('关闭后可从本机草稿继续。', 'Resume from Local drafts after closing.')
                : t(
                    '修改要求仅在当前窗口保留。',
                    'Your instructions are available only in this window.',
                  )}
            </p>
          )}
          <div className="end">
            <button className="outline" onClick={close}>
              {prior ? t('稍后继续', 'Resume later') : t('取消', 'Cancel')}
            </button>
            <button
              className="primary"
              disabled={!request.trim() || !!drawing}
              onClick={submit}
            >
              {cfg.enabled
                ? t('仅更新此图', 'Update this chart')
                : t('配置模型', 'Set up model')}
            </button>
          </div>
        </>
      ) : (
        <p>{t('这次分析没有可重绘的图表。', 'This analysis has no charts to redraw.')}</p>
      )}
    </Modal>
  )
}

function includesValue(text: string, value: number) {
  return !!text.match(numericRef)?.some((token) => matchesValue(token, value))
}

function ChartCanvas({
  chart,
  plot,
  onReady = undefined,
  onReview = undefined,
  expanded = false,
}: any) {
  const [err, setErr] = useState('')
  const [ready, setReady] = useState(false)
  useEffect(() => {
    let live = true,
      obs: ResizeObserver | undefined,
      lib: any
    const box = plot.current!
    let stopHover: (() => void) | undefined
    const minimum = figureSize(chart.layout)
    box.style.minHeight = minimum.minHeight ? minimum.minHeight + 'px' : ''
    box.style.minWidth = minimum.minWidth ? minimum.minWidth + 'px' : ''
    onReview?.(undefined)
    setErr('')
    setReady(false)
    onReady?.(false)
    import('plotly.js-dist-min')
      .then(async ({ default: Plot }) => {
        if (!live) return
        lib = Plot
        // Plotly mutates its inputs. Keep the saved analysis and other views unchanged.
        const { traces, layout = {} } = structuredClone(chart)
        if (!traces.length)
          throw Error(t('这张图缺少可显示的数据。', 'This chart has no data to display.'))
        // The optional schema validator can throw on valid charts (e.g. a
        // single scatter trace with a legend title). Still try Plotly's renderer.
        let issues: any[] = []
        try {
          issues = Plot.validate(traces, layout) || []
        } catch {
          // newPlot below handles actual rendering errors.
        }
        const typeIssue = issues.find(
          (issue) =>
            issue.container === 'data' && issue.path?.[0] === 'type' && issue.code === 'value',
        )
        if (typeIssue)
          throw Error(
            t(
              '无法识别图表类型，请重新绘图。',
              'The chart type is unsupported. Try redrawing the chart.',
            ),
          )
        if (issues.filter((issue) => issue.code === 'invisible').length === traces.length)
          throw Error(
            t(
              '当前绘图数据无法显示，请核对字段和数据维度后重新绘图。',
              'This data cannot be plotted. Check the fields and dimensions, then redraw the chart.',
            ),
          )
        await Plot.newPlot(box, traces, plotLayout(layout, traces), plotOptions)
        let lastSize = ''
        const fit = async () => {
          if (!live || !box.offsetWidth) return
          try {
            const result = await reviewPlot(
              Plot,
              box,
              chart.layout,
              box.data,
              includesValue,
              () => live,
            )
            if (live && result) {
              onReview?.({ chart, result })
              lastSize = box.clientWidth + 'x' + box.clientHeight
            }
          } catch {
            // A custom trace can omit SVG geometry. It must remain usable.
            if (live) onReview?.(undefined)
          }
        }
        await fit()
        if (live) {
          stopHover = installBarHover(box)
          setReady(true)
          onReady?.(true)
          let resizing = false
          const resized = async () => {
            if (!live || resizing || !box.offsetWidth) return
            resizing = true
            try {
              while (
                live &&
                box.offsetWidth &&
                lastSize !== box.clientWidth + 'x' + box.clientHeight
              ) {
                const target = box.clientWidth + 'x' + box.clientHeight
                await Plot.Plots.resize(box)
                if (!live) return
                await fit()
                if (!lastSize || target === box.clientWidth + 'x' + box.clientHeight) break
              }
            } catch {
              /* The chart may have been switched while resizing. */
            } finally {
              resizing = false
            }
          }
          obs = new ResizeObserver(resized)
          obs.observe(box)
        }
      })
      .catch((e) => {
        if (!live) return
        setErr(
          !lib
            ? t(
                '未能加载本地图表组件。请重新打开应用，仍无法加载时请修复安装。',
                'The local chart library could not load. Restart DataLab. If the problem persists, repair the installation.',
              )
            : systemText(e.message) ||
                t(
                  '无法显示这张图，请重新绘图。',
                  'This chart cannot be displayed. Try redrawing it.',
                ),
        )
      })
    return () => {
      live = false
      obs?.disconnect()
      stopHover?.()
      lib?.purge(box)
    }
  }, [chart, onReady, onReview])
  return (
    <div className="plotViewport" aria-busy={!ready && !err}>
      {!ready && !err && (
        <p role="status" className="plotLoading">
          {t('正在加载图表…', 'Loading chart…')}
        </p>
      )}
      {err && <div className="warning">{err}</div>}
      <div
        ref={plot}
        className="plot"
        style={{
          ...figureSize(chart.layout),
          height:
            !expanded && Number.isFinite(chart.layout?.height)
              ? Math.max(240, Math.min(1200, chart.layout.height))
              : undefined,
        }}
        hidden={!!err}
      />
    </div>
  )
}

function Chart({ chart: original, index, n }) {
  const { mention, task, notify, n: current, editChart, drawing } = useLab()
  const versions = versionsFor(current, n.id, index)
  const [version, selectVersion] = useState(versions.length)
  useEffect(() => selectVersion(versions.length), [versions.length])
  const selected = versions[version - 1]
  const chart = selected?.chart || original
  const pending =
    drawing?.id === current.id && drawing.source_run === n.id && drawing.index === index
  const plot = useRef<HTMLDivElement>(null)
  const largePlot = useRef<HTMLDivElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const [ready, setReady] = useState(false)
  const [expanded, enlarge] = useState(false)
  const [review, setReview] = useState<{ chart: any; result: Review }>()
  const exportChart = async (format) => {
    task(t('正在导出图表', 'Exporting chart'), async () => {
      const Plot = (await import('plotly.js-dist-min')).default
      const url = await exportPlot(Plot, plot.current, format, includesValue)
      const data = url.includes(';base64,')
        ? url.split(',')[1]
        : btoa(
            unescape(encodeURIComponent(decodeURIComponent(url.slice(url.indexOf(',') + 1)))),
          )
      if (await api('export', { id: n.id, name: 'chart.' + format, data }))
        notify(t('图表已导出', 'Chart exported'))
    })
  }
  return (
    <div className="chart">
      <div className="sectionTitle">
        <h3>{chart.title}</h3>
        {!!versions.length && (
          <select
            className="compact ml-auto"
            aria-label={t('图表版本', 'Chart version')}
            value={version}
            onChange={(e) => selectVersion(Number(e.target.value))}
          >
            <option value={0}>{t('原图', 'Original')}</option>
            {versions.map((v, i) => (
              <option value={i + 1} key={i}>
                {v.auto_layout ? t('排版优化', 'Layout fix') : t('重绘', 'Revision')} {i + 1}
              </option>
            ))}
          </select>
        )}
        <button
          title={t('引用图表', 'Quote chart')}
          className="mini"
          onClick={() => mention(t('图 ', 'Chart ') + (index + 1) + ' ' + chart.title)}
        >
          <Quote />
        </button>
      </div>
      <ChartCanvas
        chart={chart}
        plot={plot}
        onReady={setReady}
        onReview={setReview}
        key={version}
      />
      {review && review.chart === chart && ready && (
        <LayoutStatus
          review={review.result}
          source={n.id}
          index={index}
          base={version}
          latest={version === versions.length}
          automatic={!!selected?.auto_layout}
          matches={includesValue}
        />
      )}

      <dialog
        ref={dialog}
        className="chartDialog"
        aria-label={chart.title || t('放大查看图表', 'View enlarged chart')}
        onClose={() => enlarge(false)}
      >
        <div className="sectionTitle">
          <h3 className="truncate" title={chart.title}>
            {chart.title}
          </h3>
          <button
            className="icon"
            title={t('关闭大图', 'Close enlarged chart')}
            onClick={() => dialog.current?.close()}
          >
            <X />
          </button>
        </div>
        {expanded && <ChartCanvas chart={chart} plot={largePlot} expanded />}
      </dialog>
      <div className="row gap-2 flex-wrap chartTools">
        <button
          className="link"
          disabled={!ready}
          onClick={() => {
            dialog.current?.showModal()
            enlarge(true)
          }}
        >
          <Maximize2 /> {t('放大查看', 'Enlarge')}
        </button>
        <button
          className="link"
          disabled={!!drawing || current.status !== 'done'}
          onClick={() => editChart({ source: n.id, index, base: version })}
        >
          <SquarePen /> {pending ? t('正在重绘…', 'Redrawing…') : t('重新绘图', 'Redraw chart')}
        </button>
        <div className="row gap-3 ml-auto">
          <button className="link" disabled={!ready} onClick={() => exportChart('png')}>
            <Download />
            PNG
          </button>
          <button className="link" disabled={!ready} onClick={() => exportChart('svg')}>
            SVG
          </button>
        </div>
      </div>
      {selected?.request && !selected.auto_layout && (
        <details className="reportFold">
          <summary>{t('本次重绘要求', 'Redraw request')}</summary>
          <p className="muted">{selected.request}</p>
        </details>
      )}
    </div>
  )
}
function download(n, name, task, notify) {
  task(t('保存文件', 'Save file'), async () => {
    if (await api('export', { id: n.id, name })) notify(t('已导出', 'Exported'))
  })
}
// Do not link digits inside identifiers such as F9 to unrelated statistics.
const numericRef = /(?<![\w.])([+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)/g

function matchesValue(text: string, value: number) {
  const printed = Number(text.replace('−', '-').replaceAll(',', ''))
  if (!Number.isFinite(printed)) return false
  if (printed === value) return true
  const [number, exponent] = text.toLowerCase().split('e')
  const places = number.split('.')[1]?.length || 0
  if (!places && exponent === undefined) return false
  const precision = 10 ** (Number(exponent || 0) - places)
  return Number.isFinite(precision) && Math.abs(printed - value) < 0.500001 * precision
}

function answerExcerpt(answer: string, primary?: number) {
  // Use original clauses around the main result, including the preceding
  // comparison when the figure alone would lose its reference point.
  const limit = /[\u3400-\u9fff]/.test(answer) ? 180 : 320
  if (answer.length <= limit && answer.split('\n', 6).length < 6) return ''
  const parts = answer.split(/(?<=[。；！？\n])|(?<=[.!?;])(?=\s)/)
  const position =
    typeof primary === 'number'
      ? parts.findIndex((part) => part.match(numericRef)?.some((v) => matchesValue(v, primary)))
      : -1
  let start = Math.max(0, position)
  let excerpt = parts[start] || ''
  let end = start + 1
  while (end < parts.length && excerpt.length + parts[end].length <= limit) {
    excerpt += parts[end++]
  }
  if (excerpt.length < limit / 2) {
    while (start && excerpt.length + parts[start - 1].length <= limit) {
      excerpt = parts[--start] + excerpt
    }
  }
  return excerpt.trim() + (end < parts.length ? '…' : '')
}

function ResultTable({ table, preview, save, mention }) {
  // Large runs can return many 200-row previews. Only mount an open table.
  const [open, setOpen] = useState(preview)
  return (
    <details
      className="reportFold resultTable"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        {table.title} · {format(table.rows)} {t('行', table.rows === 1 ? 'row' : 'rows')}
      </summary>
      {open && (
        <>
          <Grid data={table.sample} />
          <div className="row flex-wrap gap-3 mt-2">
            {table.rows > table.sample?.length && (
              <small>
                {english()
                  ? `First ${format(table.sample.length)} rows. Exports include all rows.`
                  : `仅预览前 ${format(table.sample.length)} 行，导出包含完整数据。`}
              </small>
            )}
            <button onClick={() => save('tables/' + table.file)} className="link">
              <Download /> CSV
            </button>
            <button
              className="link"
              onClick={() => save('tables/' + table.file.replace('.csv', '.xlsx'))}
            >
              Excel
            </button>
            <button
              className="link ml-auto"
              onClick={() => mention(t('表格 ', 'Table ') + table.title)}
            >
              <Quote />
              {t('引用表格', 'Quote table')}
            </button>
          </div>
        </>
      )}
    </details>
  )
}

// Keep actual warnings visible without opening the entire audit trail.
function needsAttention(text: string) {
  const message = text.replace(
    /(?:未发现|没有|无)(?:明显)?(?:警告|异常|错误)|\bno (?:errors?|warnings?)\b/gi,
    '',
  )
  return /警告|失败|异常|未收敛|无法|不足|错误|暂无可显示数据|\b(warn(?:ing)?s?|fail(?:ed|ures?)?|abnormal|did not converge|cannot|unable|insufficient|errors?)\b/i.test(
    message,
  )
}

export function Evidence({ output, terminal = false, back }: any) {
  const { p, n: current, task, notify, reload, draft, mention } = useLab()
  const n = output?.source_run
    ? (p.nodes.find((x) => x.id === output.source_run) ?? p.sources?.[output.source_run])
    : current
  const all = n?.result
  const r = all && {
    ...all,
    answer: terminal ? all.answer : '',
    interpretation: terminal ? all.interpretation : '',
    next: terminal && all.model ? all.next || [] : [],
    checks: terminal ? all.checks || [] : output?.checks || [],
    metrics: terminal ? all.metrics || {} : output?.metrics || {},
    tables: output ? output.tables.map((i) => all.tables[i]).filter(Boolean) : all.tables || [],
    charts: output ? output.charts.map((i) => all.charts[i]).filter(Boolean) : all.charts || [],
  }
  const [mark, M] = useState(''),
    stats = useRef<HTMLDetailsElement>(null)
  const [index, selectChart] = useState(0)
  const [expanded, expand] = useState(false)
  const highlight = (k) => {
    M(k)
    if (stats.current) {
      stats.current.open = true
      stats.current.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }
  const save = (name) => download(n, name, task, notify)
  if (!r)
    return (
      <Empty>{t('请先采纳方案并完成运行。', 'Approve and run the plan to see results.')}</Empty>
    )
  const entries = Object.entries(r.metrics)
  const numbers = entries.filter(([, v]) => typeof v === 'number')
  const answer = String(r.answer || '')
  const excerpt = answerExcerpt(answer, r.metrics[r.primary_metric])
  const visibleAnswer = !expanded && excerpt ? excerpt : answer
  // Keep short sentences together when wrapping. Preserve explicit lines and clamped excerpts.
  const sentences =
    excerpt || visibleAnswer.includes('\n') ? [visibleAnswer] : visibleAnswer.split(/(?<=[。！？])/)
  const primary = numbers.find(([key]) => key === r.primary_metric)
  // Do not repeat the headline figure or promote arbitrary audit counts to takeaways.
  const repeated =
    primary &&
    visibleAnswer.match(numericRef)?.some((value) => matchesValue(value, Number(primary[1])))
  const highlights = answer ? (primary && !repeated ? [primary] : []) : numbers.slice(0, 3)
  const warnings: string[] = []
  const checks: string[] = []
  for (const item of r.checks) {
    const target = needsAttention(String(item)) ? warnings : checks
    target.push(item)
  }
  const risks = terminal ? r.anticipated_risks || [] : []
  const tables = r.tables.map((table, i) => (
    <ResultTable
      key={n.id + ':' + table.file + ':' + i}
      table={table}
      preview={terminal && !r.charts.length && r.tables.length === 1 && table.rows <= 6}
      save={save}
      mention={mention}
    />
  ))
  return (
    <div className="report stepEvidence">
      {terminal && (
        <div className="resultHeading">
          <h3>{t('分析结果', 'Results')}</h3>
          <div className="row gap-1 flex-wrap">
            <button
              title={t('标记为主要结果', 'Mark as primary result')}
              className="icon"
              onClick={() =>
                task(t('保存收藏', 'Save favorite'), async () => {
                  await api('favorite', { id: n.id })
                  await reload()
                })
              }
            >
              <Star
                fill={n.favorite ? '#edac37' : 'none'}
                color={n.favorite ? '#edac37' : undefined}
              />
            </button>
            <button
              className="icon"
              title={t('打开结果目录', 'Open results folder')}
              onClick={() => api('folder', { id: n.id })}
            >
              <FolderOpen />
            </button>
            <button className="link" onClick={() => save('分析报告.md')}>
              <Download />
              {t('报告', 'Report')}
            </button>
            {back && (
              <button className="link ml-3" onClick={back}>
                {t('回到流程', 'Back to steps')}
              </button>
            )}
          </div>
        </div>
      )}
      {r.answer && (
        <div className={'answer' + (excerpt && !expanded ? ' answerPreview' : '')}>
          {sentences.map((sentence, index) => (
            <span key={index} className={sentences.length > 1 ? 'answerSentence' : undefined}>
              {sentence.split(numericRef).map((text, i) => {
                if (i % 2 === 0) return text
                const matches = numbers.filter(([, v]) => matchesValue(text, Number(v)))
                const found = matches.length === 1 ? matches[0] : null
                return found ? (
                  <button
                    key={i}
                    title={t('查看指标 ', 'View metric ') + found[0]}
                    className={
                      found[0] === r.primary_metric ? 'numberLink primaryValue' : 'numberLink'
                    }
                    onClick={() => highlight(found[0])}
                  >
                    {text}
                  </button>
                ) : (
                  text
                )
              })}
            </span>
          ))}
        </div>
      )}
      {excerpt && (
        <button
          className="link mt-1 text-sm"
          aria-expanded={expanded}
          onClick={() => expand(!expanded)}
        >
          {expanded ? t('收起结论', 'Show less') : t('展开完整结论', 'Show full answer')}
        </button>
      )}
      {!!highlights.length && (
        <div className="highlights">
          {highlights.map(([k, v]) => (
            <button
              key={k}
              onClick={() => highlight(k)}
              title={t('查看完整数值 ', 'View full value ') + String(v)}
            >
              <small>{k}</small>
              <b>{metricLabel(k, v)}</b>
            </button>
          ))}
        </div>
      )}
      {warnings.map((warning, i) => (
        <p className="resultCaution" key={i}>
          <Info size={15} /> {systemText(warning)}
        </p>
      ))}
      {r.charts.length > 1 && (
        <div className="row spread mb-2 gap-4">
          <select
            aria-label={t('选择图表', 'Choose chart')}
            value={index}
            onChange={(e) => selectChart(Number(e.target.value))}
          >
            {r.charts.map((x, i) => (
              <option key={i} value={i}>
                {t('图 ', 'Chart ')}
                {i + 1}　{x.title}
              </option>
            ))}
          </select>
          <small className="shrink-0">
            {index + 1} / {r.charts.length}
          </small>
        </div>
      )}
      {r.charts[index] && (
        <Chart
          n={n}
          chart={r.charts[index]}
          index={output?.charts[index] ?? index}
          key={index}
        />
      )}
      {r.tables.length > 3 ? (
        <details className="reportFold resultTables">
          <summary>
            {t('统计表', 'Tables')} · {r.tables.length}
          </summary>
          {tables}
        </details>
      ) : (
        tables
      )}
      {!!entries.length && (
        <details className="reportFold" ref={stats}>
          <summary>
            {t('全部统计指标', 'All metrics')} · {entries.length}
            {t(' 项', '')}
          </summary>
          <div className="end mb-2">
            <button className="link" onClick={() => mention(t('统计指标 ', 'Metric ') + mark)}>
              <Quote />
              {t('引用', 'Quote')}
            </button>
          </div>
          <Grid
            mark={mark}
            data={Object.entries(r.metrics)
              .sort(([a], [b]) => Number(b === mark) - Number(a === mark))
              .map(([k, v]) => ({
                [t('指标', 'Metric')]: k,
                [t('计算值', 'Value')]: format(v),
                [t('完整数值', 'Full value')]: String(v ?? '—'),
              }))}
          />
        </details>
      )}
      {r.interpretation && r.interpretation.trim() !== answer.trim() && (
        <details className="reportFold">
          <summary>{t('如何理解结果', 'Interpreting the results')}</summary>
          <div className="insight">
            <Md>{r.interpretation}</Md>
          </div>
        </details>
      )}
      {(!!checks.length || !!risks.length) && (
        <details className="reportFold qualityDetails">
          <summary>{t('数据质量与局限', 'Data quality and limitations')}</summary>
          {!!checks.length && (
            <>
              <b>{t('实际检查', 'Observed checks')}</b>
              <ul>
                {checks.map((item, i) => (
                  <li key={i}>{systemText(item)}</li>
                ))}
              </ul>
            </>
          )}
          {!!risks.length && (
            <>
              <b>{t('方案预期风险', 'Potential risks in the plan')}</b>
              <ul>
                {risks.map((risk, i) => (
                  <li key={i}>{risk}</li>
                ))}
              </ul>
            </>
          )}
        </details>
      )}
      {!!r.next.length && (
        <details className="reportFold">
          <summary>{t('下一步探索', 'Explore next')}</summary>
          {r.next.map((item, i) => (
            <button
              key={i}
              className="promptItem"
              onClick={() => draft({ question: n.question, parent: n.id, request: item })}
            >
              {item}
              <ArrowRight className="ml-auto" />
            </button>
          ))}
        </details>
      )}
      {terminal && r.checkpoint && (
        <details className="reportFold">
          <summary>{t('旧版预处理样例', 'Legacy preprocessing sample')}</summary>
          <Grid data={r.checkpoint.sample} />
        </details>
      )}
      {terminal && (
        <small className="runFootnote" title={n.plan.full_name || n.plan.name}>
          {english() ? `Run ${n.serial}` : `第 ${n.serial} 次运行`}
          {n.code_seconds != null
            ? t('　计算用时 ', ' · Calculation time ') + duration(n.code_seconds)
            : ''}
        </small>
      )}
    </div>
  )
}
