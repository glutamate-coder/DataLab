// Inspect the rendered chart, not the source strings or a list of chart templates.
// Geometry stays in the webview. Only compact, enumerated diagnostics may leave it.
export type ItemKind =
  | 'tick'
  | 'axis'
  | 'title'
  | 'legend'
  | 'annotation'
  | 'point'
  | 'marker'
  | 'bar'
  | 'slice'
  | 'cell'
  | 'colorbar'
  | 'other'
export type LayoutItem = {
  el: Element
  rect: DOMRect
  kind: ItemKind
  axis?: string
  trace?: number
  index?: number
}
export type Collision = {
  a: LayoutItem
  b?: LayoutItem
  edge?: 'left' | 'right' | 'top' | 'bottom'
  pixels: number
}
export type Audit = {
  hits: Collision[]
  score: number
  inspected: number
  limited: boolean
  labels: Record<string, number>
}
type Point = { x: number; y: number }

function details(el: Element): Omit<LayoutItem, 'rect' | 'el'> {
  const css = el.getAttribute('class') || ''
  if (el.matches('g.legend')) return { kind: 'legend' }
  if (el.matches('g.annotation'))
    return { kind: 'annotation', index: Number(el.getAttribute('data-index')) }
  if (el.closest('.colorbar')) return { kind: 'colorbar' }
  if (el.closest('.g-gtitle')) return { kind: 'title' }
  const title = /^([xy])(\d*)title\b/.exec(css)
  if (title) return { kind: 'axis', axis: title[1] + 'axis' + title[2] }
  const tick = /^([xy])(\d*)tick\b/.exec(el.parentElement?.getAttribute('class') || '')
  if (tick) return { kind: 'tick', axis: tick[1] + 'axis' + tick[2] }
  const kind = el.matches('path.point')
    ? 'marker'
    : el.closest('.barlayer,.funnellayer')
      ? 'bar'
      : el.closest('.textpoint')
        ? 'point'
        : el.closest('.slicetext,.slice')
          ? 'slice'
          : el.closest('.hmtext,.heatmap-label,.heatmaplayer')
            ? 'cell'
            : 'other'
  const group = (el.closest('.trace,.hm') as any)?.__data__
  const data = (el as any).__data__ || (el.parentElement as any)?.__data__
  const trace = group?.[0]?.trace?.index ?? group?.trace?.index ?? data?.trace?.index
  const index = data?.i ?? data?.ptNumber ?? data?.pts?.[0]
  return {
    kind,
    trace: Number.isInteger(trace) ? trace : undefined,
    index: Number.isInteger(index) ? index : undefined,
  }
}

// Rotated tick labels often have intersecting screen rectangles while the
// printed text is disjoint. Project their true quadrilaterals on both axes.
function corners(item: LayoutItem): Point[] {
  const el = item.el as SVGGraphicsElement
  const m = el.getScreenCTM?.()
  if (m && (Math.abs(m.b) > 0.01 || Math.abs(m.c) > 0.01)) {
    const { x, y, width: w, height: h } = el.getBBox()
    return [
      [x, y],
      [x + w, y],
      [x + w, y + h],
      [x, y + h],
    ].map(([x, y]) => new DOMPoint(x, y).matrixTransform(m))
  }
  const { left: l, right: r, top: t, bottom: b } = item.rect
  return [
    { x: l, y: t },
    { x: r, y: t },
    { x: r, y: b },
    { x: l, y: b },
  ]
}

function intersects(a: Point[], b: Point[]) {
  for (const poly of [a, b]) {
    for (let i = 0; i < 2; i++) {
      const x = poly[i + 1].x - poly[i].x,
        y = poly[i + 1].y - poly[i].y
      const project = (p: Point) => p.x * x + p.y * y
      const p = a.map(project),
        q = b.map(project)
      const overlap =
        Math.min(Math.max(...p), Math.max(...q)) - Math.max(Math.min(...p), Math.min(...q))
      if (overlap <= 2 * Math.hypot(x, y)) return false
    }
  }
  return true
}

export function inspectLayout(box: HTMLElement): Audit {
  const bounds = box.getBoundingClientRect()
  const hits: Collision[] = []
  const items: LayoutItem[] = []
  const polygons = new Map<LayoutItem, Point[]>()
  function polygon(item: LayoutItem) {
    if (!polygons.has(item)) polygons.set(item, corners(item))
    return polygons.get(item)!
  }
  let limited = false
  const elements = box.querySelectorAll(
    'svg.main-svg g.legend,svg.main-svg g.annotation,svg.main-svg .cbfills,svg.main-svg text',
  )
  for (const el of elements) {
    if (items.length >= 2000) {
      limited = true
      break
    }
    if (el.closest('.hoverlayer,.modebar,.rangeslider-container,.draglayer,.selectionlayer'))
      continue
    if (el.tagName === 'text' && (!el.textContent?.trim() || el.closest('g.legend,g.annotation')))
      continue
    // Callout arrows intentionally cross the chart; only their text occupies label space.
    const rect = (
      el.matches('g.annotation') ? el.querySelector('.annotation-text') || el : el
    ).getBoundingClientRect()
    if (rect.width < 1 || rect.height < 1) continue
    const style = getComputedStyle(el)
    if (
      style.visibility === 'hidden' ||
      style.opacity === '0' ||
      el.closest('svg [style*="opacity: 0;"]')
    )
      continue
    const item: LayoutItem = { el, rect, ...details(el) }
    if (
      item.kind === 'slice' &&
      el.closest('.treemaplayer,.iciclelayer,.sunburstlayer') &&
      rect.width < 3
    )
      continue
    items.push(item)
    for (const edge of ['left', 'top', 'right', 'bottom'] as const) {
      const delta = (rect[edge] - bounds[edge]) * (edge === 'top' || edge === 'left' ? -1 : 1)
      if (delta > 2.5) hits.push({ a: item, edge, pixels: Math.ceil(delta) })
    }
  }
  const labels: Record<string, number> = {}
  for (const { kind } of items) {
    // Tick density is expected to change when Plotly rescales an axis.
    if (kind !== 'tick' && kind !== 'other') labels[kind] = (labels[kind] || 0) + 1
  }
  const inspected = items.length
  // Markers are obstacles for labels, never for one another. Data-point
  // overlap is a property of the observations, not a layout error.
  if (items.some((o) => o.kind === 'point' || o.kind === 'bar')) {
    const points = box.querySelectorAll('svg.main-svg .scatterlayer .points path.point')
    if (points.length <= 2000) {
      for (const el of points) {
        const rect = el.getBoundingClientRect()
        if (rect.height < 3 || rect.width < 3 || el.closest('svg [style*="opacity: 0;"]')) continue
        items.push({ el, rect, ...details(el) })
      }
    } else limited = true
  }
  items.sort((a, b) => a.rect.left - b.rect.left)
  let comparisons = 0
  // Sweep in screen order; cap work on very large heatmaps and networks.
  outer: for (let i = 0; i < items.length; i++) {
    const a = items[i],
      r = a.rect
    for (let j = i + 1; j < items.length; j++) {
      const b = items[j],
        s = b.rect
      if (s.left >= r.right - 2) break
      if (a.kind === 'marker' || b.kind === 'marker') {
        const [point, label] = a.kind === 'marker' ? [a, b] : [b, a]
        if (label.kind !== 'point' && label.kind !== 'bar') continue
        if (point.trace === label.trace && point.index === label.index) continue
      }
      if (++comparisons > 180000 || hits.length >= 400) {
        limited = true
        break outer
      }
      const depth = Math.min(
        Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top),
        Math.min(r.right, s.right) - s.left,
      )
      if (depth <= 2 || !intersects(polygon(a), polygon(b))) continue
      hits.push({ a, b, pixels: Math.ceil(depth) })
    }
  }
  hits.sort((a, b) => b.pixels - a.pixels)
  return {
    hits,
    inspected,
    labels,
    limited,
    score: hits.reduce((s, h) => s + 8 + Math.min(h.pixels, 80), 0),
  }
}

export function diagnostics(hits: Collision[]) {
  return hits.slice(0, 12).map(({ a, b, edge, pixels }) => ({
    kind: a.kind,
    trace: a.trace,
    index: a.index,
    axis: a.axis,
    other: b?.kind,
    otherTrace: b?.trace,
    otherIndex: b?.index,
    otherAxis: b?.axis,
    edge,
    pixels,
  }))
}
