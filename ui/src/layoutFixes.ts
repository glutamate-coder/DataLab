import type { Collision, LayoutItem } from './layoutAudit'

type Edit = Record<string, any>
type Rect = Pick<DOMRect, 'left' | 'top' | 'right' | 'bottom'>
const intersects = (a: Rect, b: Rect) =>
  a.left < b.right + 2 && a.right > b.left - 2 && a.top < b.bottom + 2 && a.bottom > b.top - 2
const inside = (a: Rect, b: Rect) =>
  a.left >= b.left && a.right <= b.right && a.top >= b.top && a.bottom <= b.bottom
const smaller = (font: any, by = 2) =>
  typeof font === 'number' && font > 10 ? Math.max(10, font - by) : undefined

// Plotly positions scatter text relative to its marker. Choose a free one of
// the eight native anchors, not an absolute offset that breaks after zooming.
function placePoints(
  box: HTMLElement,
  items: LayoutItem[],
  data: any[],
  edit: (i: number) => Edit,
  retry: boolean,
) {
  if (!items.length || items.length > 250) return
  const moving = new Set(items.map((item) => item.el))
  const fixed = box.querySelectorAll('.textpoint text,.annotation-text,.legend,.bartext')
  if (fixed.length > 1500) return
  // A fixed neighbour may be blocking every valid anchor. On the last
  // attempt give crowded labels priority, then place their neighbours.
  if (retry && items.length < 100) {
    const crowded = items.map(
      ({ rect: r }) =>
        new DOMRect(r.left - r.width, r.top - r.height * 2, r.width * 3, r.height * 5),
    )
    for (const el of fixed) {
      if (items.length >= 250) break
      if (moving.has(el) || !el.closest('.textpoint')) continue
      const rect = el.getBoundingClientRect()
      if (!crowded.some((r) => intersects(r, rect))) continue
      const trace = (el.closest('.trace') as any)?.__data__?.[0]?.trace?.index
      const index = (el as any).__data__?.i
      if (!Number.isInteger(trace) || !Number.isInteger(index)) continue
      items.push({ kind: 'point', trace, index, el, rect })
      moving.add(el)
    }
  }
  const dots = box.querySelectorAll('.scatterlayer .point')
  const markers = dots.length > 2500 ? [] : Array.from(dots, (el) => el.getBoundingClientRect())
  const blocked = Array.from(fixed)
    .filter((el) => !moving.has(el))
    .map((el) => el.getBoundingClientRect())
  const limits = new Map<string, DOMRect>()
  for (const panel of box.querySelectorAll('.nsewdrag[data-subplot]'))
    limits.set(panel.getAttribute('data-subplot')!, panel.getBoundingClientRect())
  const canvas = box.getBoundingClientRect()
  const pending = items.flatMap(({ el, rect, trace, index }) => {
    if (trace === undefined || index === undefined || data[trace]?.type !== 'scatter') return []
    const t = data[trace]
    const ctm = (el.parentElement?.parentElement as unknown as SVGGraphicsElement)?.getScreenCTM?.()
    if (!ctm || !el.hasAttribute('x') || !(index >= 0 && index < t._length && t._length <= 20000))
      return []
    const p = new DOMPoint(
      Number(el.getAttribute('x')),
      Number(el.getAttribute('y')),
    ).matrixTransform(ctm)
    const radius = 1 + 1.25 * ((el as any).__data__?.mrc || 0)
    const bounds = limits.get(t.xaxis + t.yaxis) || canvas
    const options: { rect: DOMRect; markerCount: number; anchor: string }[] = []
    for (const [dx, dy] of [
      [-1, 0],
      [1, 0],
      [-1, -1],
      [1, -1],
      [0, -1],
      [0, 1],
      [-1, 1],
      [1, 1],
    ]) {
      const x = p.x + dx * (radius + rect.width / 2)
      const y = p.y + dy * (radius + rect.height / 2) - 1
      const candidate = new DOMRect(
        x - rect.width / 2,
        y - rect.height / 2,
        rect.width,
        rect.height,
      )
      if (!inside(candidate, bounds) || blocked.some((r) => intersects(candidate, r))) continue
      let count = 0
      for (const m of markers) if (intersects(candidate, m)) count++
      const anchor = ['top', 'middle', 'bottom'][dy + 1] + ' ' + ['left', 'center', 'right'][dx + 1]
      options.push({ rect: candidate, markerCount: count, anchor })
    }
    options.sort((a, b) => a.markerCount - b.markerCount)
    return [
      { trace, index, rect, options, free: options.filter((x) => x.markerCount === 0).length },
    ]
  })
  // Reserve space for labels with the fewest valid positions first.
  const placed: Rect[] = []
  for (const { trace, index, rect, options } of pending.sort((a, b) => a.free - b.free)) {
    const chosen = options.find((o) => !placed.some((r) => intersects(o.rect, r)))
    const t = data[trace]
    const previous = Array.isArray(t.textposition) ? t.textposition[index] : t.textposition
    if (chosen && chosen.anchor !== previous) {
      const patch = edit(trace)
      patch.textposition ??= Array.from(
        { length: t._length },
        (_, k) =>
          (Array.isArray(t.textposition) ? t.textposition[k] : t.textposition) || 'middle center',
      )
      patch.textposition[index] = chosen.anchor
    }
    placed.push(chosen?.rect || rect)
  }
}

function moveNotes(box: HTMLElement, items: LayoutItem[], full: any, patch: Edit) {
  if (!items.length || items.length > 100) return
  const rects = new Map<Element, Rect>()
  for (const el of box.querySelectorAll('g.annotation,g.legend,svg.main-svg text')) {
    if (el.closest('.hoverlayer') || (el.tagName === 'text' && el.closest('g.annotation,g.legend')))
      continue
    if (rects.size >= 1200) return
    rects.set(el, el.getBoundingClientRect())
  }
  const canvas = box.getBoundingClientRect()
  for (const { el, rect, index } of items) {
    if (index === undefined) continue
    const note = full.annotations?.[index]
    if (!note || (note.showarrow && (note.axref !== 'pixel' || note.ayref !== 'pixel'))) continue
    const key = 'annotations[' + index + '].'
    // Preserve data anchors. Only shift the text end of an arrow.
    const room = note.showarrow || (note.xref === 'paper' && note.yref === 'paper') ? 85 : 24
    for (const [dx, dy] of [
      [0, -1],
      [0, 1],
      [-1, 0],
      [1, 0],
      [-1, -1],
      [1, -1],
      [-1, 1],
      [1, 1],
    ]) {
      const x = dx * Math.min(room, Math.ceil(rect.width + 6)),
        y = dy * Math.min(room, Math.ceil(rect.height + 6))
      const next = new DOMRect(rect.left + x, rect.top + y, rect.width, rect.height)
      if (
        !inside(next, canvas) ||
        Array.from(rects).some(([other, r]) => other !== el && intersects(next, r))
      )
        continue
      if (note.showarrow) {
        patch[key + 'ax'] = note.ax + x
        patch[key + 'ay'] = note.ay + y
      } else {
        patch[key + 'xshift'] = (note.xshift || 0) + x
        patch[key + 'yshift'] = (note.yshift || 0) - y
      }
      rects.set(el, next)
      break
    }
  }
}

function moveLegend(full: any, patch: Edit, pass: number) {
  // Use Plotly's margin negotiation so a legend stays outside the plot.
  const top = pass === 0 && full.legend?.orientation === 'h' && full.legend.y >= 0.8
  const right = !top && pass < 2 && full.width >= 520 && full.height >= 250
  Object.assign(patch, {
    'legend.orientation': right ? 'v' : 'h',
    'legend.xref': 'paper',
    'legend.yref': 'paper',
    'legend.x': right ? 1.04 : 0.5,
    'legend.xanchor': right ? 'left' : 'center',
    'legend.y': top ? 1.06 : right ? 1 : -(full._size.b + 10) / Math.max(100, full._size.h),
    'legend.yanchor': top ? 'bottom' : 'top',
  })
}

// One bounded attempt. The caller re-measures and rolls back regressions.
export async function fixLayout(
  Plot: any,
  box: HTMLElement,
  hits: Collision[],
  pass: number,
): Promise<boolean> {
  if (!hits.length || !box.isConnected) return false
  const { _fullData: data, _fullLayout: full } = box as any
  const patch: Edit = {},
    styles = new Map<number, Edit>()
  const edit = (i: number) => {
    if (!styles.has(i)) styles.set(i, {})
    return styles.get(i)!
  }
  const involved = new Set<LayoutItem>()
  const crowdedAxes = new Set<string>()
  for (const { a, b, edge, pixels } of hits) {
    if (edge) {
      const side = edge[0]
      const key = 'margin.' + side
      const limit = (side === 't' || side === 'b' ? box.clientHeight : box.clientWidth) * 0.36
      if (full._size[side] < limit)
        patch[key] = Math.max(
          patch[key] || 0,
          Math.ceil(Math.min(limit, full._size[side] + pixels + 8)),
        )
    }
    if (a.kind === 'legend' || b?.kind === 'legend') {
      moveLegend(full, patch, pass)
      continue
    }
    if (a.kind === 'tick' && b?.kind === 'tick' && a.axis && b.axis){
      if(a.axis === b.axis)crowdedAxes.add(a.axis)
      else if(a.axis[0]!==b.axis[0]){
        const axis=a.axis.startsWith('x')?a.axis:b.axis
        patch[axis+'.ticklabelstandoff']=Math.min(24,(full[axis]?.ticklabelstandoff||0)+Math.min(10,pixels+3))
      }
    }
    involved.add(a)
    if (b) involved.add(b)
  }
  const points: LayoutItem[] = [],
    notes: LayoutItem[] = []
  for (const item of involved) {
    const { kind, axis, trace } = item
    if (axis && full[axis]) {
      const ax = full[axis]
      patch[axis + '.automargin'] = true
      if (kind === 'axis')
        patch[axis + '.title.standoff'] = Math.max(8, ax.title?.standoff || 0) + 5
      if (crowdedAxes.has(axis)) {
        if (axis.startsWith('x'))
          patch[axis + '.tickangle'] =
            !pass && (ax.tickangle === 'auto' || !ax.tickangle) ? -45 : -90
        const size = smaller(ax.tickfont?.size)
        if (size && (pass || axis.startsWith('y'))) patch[axis + '.tickfont.size'] = size
      }
    }
    if (kind === 'annotation') notes.push(item)
    if (kind === 'point') points.push(item)
    if (kind === 'title') {
      patch['title.automargin'] = true
      patch['title.x'] = 0.5
      patch['title.xanchor'] = 'center'
      const size = smaller(full.title.font?.size)
      if (pass && size) patch['title.font.size'] = size
    }
    if (trace === undefined || !data[trace]) continue
    const t = data[trace]
    if (kind === 'slice' && t.type === 'pie') {
      edit(trace).automargin = true
      edit(trace).textposition = t.textposition === 'outside' ? 'auto' : 'outside'
    }
    if (kind === 'bar' && t.type === 'bar' && t.textposition !== 'inside') {
      Object.assign(edit(trace), {
        textposition: 'inside',
        insidetextanchor: 'start',
        textangle: 0,
        constraintext: t.orientation === 'v' ? 'none' : 'inside',
      })
    }
    if (
      kind === 'cell' &&
      !pass &&
      t.type === 'heatmap' &&
      t.colorbar?.title?.side === 'top' &&
      t.colorbar?.orientation === 'v'
    ) {
      edit(trace)['colorbar.title.side'] = 'right'
    }
    if (kind === 'cell' || (pass && (kind === 'slice' || kind === 'bar' || kind === 'point'))) {
      const size = smaller(t.textfont?.size)
      if (size) edit(trace)['textfont.size'] = size
    }
  }
  placePoints(box, points, data, edit, pass === 2)
  moveNotes(box, notes, full, patch)
  if (pass === 1) {
    const w = box.clientWidth,
      h = box.clientHeight
    if (w < 900) box.style.minWidth = Math.min(900, Math.max(650, w + 130)) + 'px'
    if (h < 600) box.style.minHeight = Math.min(600, h + 90) + 'px'
    if (w !== box.clientWidth || h !== box.clientHeight) patch.autosize = true
  }
  if (Object.keys(patch).length) await Plot.relayout(box, patch)
  // Batch traces sharing the same keys. Wrapping each attribute in an
  // outer array tells Plotly to keep point-wise arrays intact.
  const batches = new Map<string, number[]>()
  for (const [i, style] of styles) {
    const key = Object.keys(style).sort().join(',')
    if (!batches.has(key)) batches.set(key, [])
    batches.get(key)!.push(i)
  }
  for (const [key, indices] of batches) {
    if (!box.isConnected) return false
    const values = Object.fromEntries(
      key.split(',').map((k) => [k, indices.map((i) => styles.get(i)![k])]),
    )
    await Plot.restyle(box, values, indices)
  }
  return !!(batches.size || Object.keys(patch).length)
}
