import { fitFigure, figureSize } from './chartLayout'
import { diagnostics, inspectLayout, type Audit } from './layoutAudit'
import { fixLayout } from './layoutFixes'

export const plotOptions = { displaylogo: false, displayModeBar: false, responsive: true }

// Set defaults on the renderer only. A figure or its template can supply its own palette.
const seriesRGB = [
  '74, 113, 154',
  '172, 128, 83',
  '67, 132, 121',
  '136, 115, 163',
  '182, 94, 101',
  '83, 137, 154',
  '138, 140, 69',
  '166, 88, 133',
  '99, 105, 151',
  '103, 85, 73',
]

export function plotLayout(layout: any, traces: any[]) {
  // Use lighter fills only when all boxes follow the default series order.
  const plainBoxes =
    !layout?.template &&
    !layout?.colorway &&
    traces.every(
      (t) => t.type === 'box' && !t.fillcolor && !t.line?.color && !t.marker?.color,
    )
  // Plotly 3 expects title objects. Preserve units on plots generated using
  // the older string shorthand, including independently anchored subplots.
  const axes = Object.fromEntries(
    Object.entries<any>(layout || {})
      .filter(([key, axis]) => /^[xy]axis\d*$/.test(key) && typeof axis?.title === 'string')
      .map(([key, axis]) => [key, { ...axis, title: { text: axis.title } }]),
  )
  return {
    margin: { t: 24, r: 30, b: 50, l: 60 },
    font: { family: 'Segoe UI, Microsoft YaHei', size: 12, color: '#505f70' },
    ...(!layout?.template?.layout?.colorway && {
      colorway: seriesRGB.map((rgb) => `rgb(${rgb})`),
    }),
    ...(plainBoxes && {
      template: { data: { box: seriesRGB.map((rgb) => ({ fillcolor: `rgba(${rgb}, 0.24)` })) } },
    }),
    ...layout,
    ...axes,
    width: undefined,
    height: undefined,
    autosize: true,
  }
}

function snapshot(box: HTMLElement) {
  const graph = box as any
  return {
    data: structuredClone(graph.data),
    layout: structuredClone(graph.layout),
    minWidth: box.style.minWidth,
    minHeight: box.style.minHeight,
  }
}

export type Review = {
  width: number
  height: number
  issues: ReturnType<typeof diagnostics>
  limited: boolean
  before: number
  remaining: number
  inspected: number
  labels: Audit['labels']
}

function report(box: HTMLElement, before: number, current: Audit): Review {
  return {
    width: Math.min(box.offsetWidth, box.closest('.plotViewport')?.clientWidth || box.offsetWidth),
    height: box.offsetHeight,
    issues: diagnostics(current.hits),
    limited: current.limited,
    before,
    remaining: current.hits.length,
    inspected: current.inspected,
    labels: current.labels,
  }
}

function keepsLabels(original: Audit['labels'], next: Audit['labels']) {
  return Object.entries(original).every(([kind, count]) => (next[kind] || 0) >= count)
}

// Keep the best measured view. A speculative restyle that hides data or makes
// the overlap worse cannot replace the user's last usable chart.
export async function reviewPlot(
  Plot,
  box: HTMLElement,
  layout: any,
  traces: any[],
  matches: (s: string, v: number) => boolean,
  live = () => true,
): Promise<Review | undefined> {
  if (!box.isConnected || !box.offsetWidth || !live()) return
  const before = inspectLayout(box)
  // Dense edge lists sometimes have one unnamed line per connection.
  // Plotly otherwise invents a long "trace 0, trace 1, ..." legend. Respect
  // any explicit name or visibility and keep all lines and hover values.
  if (traces.length > 6 && box.querySelector('.legend')) {
    const edges = traces.flatMap((trace, index) =>
      trace.type === 'scatter' &&
      trace.mode === 'lines' &&
      trace.name === undefined &&
      trace.showlegend === undefined &&
      trace.x?.length === 2 &&
      trace.y?.length === 2
        ? [index]
        : [],
    )
    if (edges.length >= 6 && traces.some((trace) => trace.mode?.includes('markers') && trace.name))
      await Plot.restyle(box, { showlegend: false }, edges)
  }
  await fitFigure(Plot, box, layout, traces, matches)
  if (!live() || !box.isConnected) return
  let best = inspectLayout(box)
  if (!best.hits.length || best.limited) return report(box, before.hits.length, best)
  let saved = snapshot(box)
  let current = best
  let restore = false
  for (let pass = 0; pass < 3 && current.hits.length; pass++) {
    if (!live() || !box.isConnected) return
    try {
      const changed = await fixLayout(Plot, box, current.hits, pass)
      if (!changed) continue
      if (!live() || !box.isConnected) return
      await fitFigure(Plot, box, layout, (box as any).data, matches)
      if (!live() || !box.isConnected) return
      current = inspectLayout(box)
      restore = true
      if (
        current.score < best.score &&
        current.hits.length <= best.hits.length &&
        keepsLabels(best.labels, current.labels) &&
        !current.limited
      ) {
        saved = snapshot(box)
        best = current
        restore = false
      }
    } catch {
      restore = true
      break
    }
  }
  if (restore && live() && box.isConnected) {
    box.style.minHeight = saved.minHeight
    box.style.minWidth = saved.minWidth
    await Plot.react(box, saved.data, saved.layout, plotOptions)
    best = inspectLayout(box)
  }
  return report(box, before.hits.length, best)
}

// Render a candidate under the same CSS and dimensions before saving it.
// An off-screen plot must remain measurable; display:none would hide collisions.
async function withPreview<T>(
  Plot,
  chart: any,
  width: number,
  height: number,
  matches: (s: string, v: number) => boolean,
  read: (box: HTMLElement, review: Review | undefined) => T | Promise<T>,
): Promise<T> {
  const box = document.createElement('div')
  box.className = 'plot'
  const { minWidth, minHeight } = figureSize(chart.layout)
  Object.assign(box.style, {
    position: 'fixed',
    top: '0',
    left: '-12000px',
    opacity: '0',
    pointerEvents: 'none',
    width: width + 'px',
    height: height + 'px',
    minHeight: (minHeight || 0) + 'px',
    minWidth: (minWidth || 440) + 'px',
  })
  box.setAttribute('aria-hidden', 'true')
  document.body.appendChild(box)
  try {
    const { traces, layout = {} } = structuredClone(chart)
    await Plot.newPlot(box, traces, plotLayout(layout, traces), { ...plotOptions, responsive: false })
    const tested = await reviewPlot(Plot, box, chart.layout, traces, matches)
    return await read(box, tested)
  } finally {
    box.remove()
    Plot.purge(box)
  }
}

export async function checkCandidate(
  Plot,
  chart: any,
  initial: Review,
  matches: (s: string, v: number) => boolean,
) {
  const height = Number.isFinite(chart.layout?.height)
    ? Math.max(240, Math.min(1200, chart.layout.height))
    : initial.height
  return withPreview(
    Plot,
    chart,
    initial.width,
    height,
    matches,
    (_, tested) =>
      !!tested &&
      tested.inspected > 0 &&
      !tested.limited &&
      !tested.remaining &&
      keepsLabels(initial.labels, tested.labels),
  )
}

// Plotly lays out a new canvas when exporting. Check that size locally too,
// while preserving the current zoom and visibility of each trace.
export async function exportPlot(Plot, graph, format, matches) {
  const width = Math.max(1150, graph.clientWidth),
    height = Math.max(650, graph.clientHeight)
  const current = inspectLayout(graph)
  const encode = (box) =>
    Plot.toImage(box, {
      format,
      width: box.clientWidth,
      height: box.clientHeight,
      scale: format === 'png' ? 2 : 1,
    })
  if (width === graph.clientWidth && height === graph.clientHeight) return encode(graph)
  try {
    return await withPreview(
      Plot,
      { traces: graph.data, layout: graph.layout },
      width,
      height,
      matches,
      (preview, report) =>
        encode(
          report &&
            !report.limited &&
            report.remaining <= current.hits.length &&
            keepsLabels(current.labels, report.labels)
            ? preview
            : graph,
        ),
    )
  } catch {
    return encode(graph)
  }
}
