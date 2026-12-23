import { fitHorizontalBars } from './barLabels'

// Measure the rendered SVG rather than guessing label size from the data.
// Only the local Plotly view changes. The approved figure, traces and saved
// versions remain the source of truth for another render or a redraw.
type Bounds = Pick<DOMRect, 'top' | 'bottom' | 'left' | 'right'>
const overlaps = (a: Bounds, b: Bounds, pad = 2) =>
  a.left < b.right + pad &&
  a.right + pad > b.left &&
  a.top < b.bottom + pad &&
  a.bottom + pad > b.top

function exterior(note: any) {
  return (
    note &&
    note.visible !== false &&
    note.yref === 'paper' &&
    typeof note.y === 'number' &&
    (note.y < 0 ||
      note.y > 1 ||
      (note.y === 0 && note.yshift < 0) ||
      (note.y === 1 && note.yshift > 0)) &&
    note.showarrow === false
  )
}

// An annotation between subplot rows is inside the paper, but outside the
// data. Only use gaps shared by all panels, never move a label on a series.
function rowGap(note: any, layout: any) {
  if (
    note?.visible === false ||
    note?.showarrow !== false ||
    note.yref !== 'paper' ||
    typeof note.y !== 'number' ||
    note.y <= 0 ||
    note.y >= 1
  )
    return
  let above = 1,
    below = 0
  for (const [key, axis] of Object.entries<any>(layout)) {
    if (!/^yaxis\d*$/.test(key) || !Array.isArray(axis?.domain)) continue
    const [low, high] = axis.domain
    if (low >= note.y) above = Math.min(above, low)
    else if (high <= note.y) below = Math.max(below, high)
    else return
  }
  if (above < 1 && below > 0 && above > below) return { above, below }
}

export function figureSize(layout: any = {}) {
  const axes = Object.entries<any>(layout).filter(
    ([key, value]) => /^xaxis\d*$/.test(key) && Array.isArray(value?.domain),
  )
  const columns = new Set(axes.map(([, axis]) => axis.domain[0])).size
  const margins = layout.margin || {}
  const notes = Array.isArray(layout.annotations) && layout.annotations.some(exterior)
  const minHeight = notes
    ? Math.min(680, Math.max(360, 215 + (Number(margins.b) || 60) + (Number(margins.t) || 50)))
    : undefined
  return { minHeight, minWidth: columns > 1 ? Math.min(1700, columns * 255 + 50) : undefined }
}

function boxForTrace(box: HTMLElement, trace: any) {
  const id = (trace.xaxis || 'x') + (trace.yaxis || 'y')
  if (!/^x\d*y\d*$/.test(id)) return
  const panel = box.querySelector('.subplot.' + id)
  const bounds = box.querySelector('.nsewdrag[data-subplot="' + id + '"]')?.getBoundingClientRect()
  return panel && bounds?.width ? { panel, bounds } : undefined
}

// Group traces by their own axes. A second panel may have completely
// different units, scales and error bars.
async function fitBars(
  Plot,
  box: HTMLElement,
  traces: any[],
  matches: (s: string, v: number) => boolean,
) {
  const positions = new Map<Element, number>()
  for (const [i, trace] of traces.entries()) {
    if (trace.type !== 'bar' || trace.visible === false || trace.visible === 'legendonly') continue
    const area = boxForTrace(box, trace)
    if (!area) continue
    const { panel, bounds } = area
    const j = positions.get(panel) || 0
    positions.set(panel, j + 1)
    const group = () => panel.querySelectorAll('.barlayer .trace.bars')[j]
    const labels = () =>
      Array.from(group()?.querySelectorAll('text.bartext') || [], (el) =>
        el.getBoundingClientRect(),
      )
    if (!group()?.querySelector('text.bartext')) continue
    const horizontal = trace.orientation === 'h'
    const axis = horizontal ? 'x' : 'y'
    const values = trace[axis]
    const errors = () =>
      Array.from(panel.querySelectorAll('.errorbar path'), (el) => el.getBoundingClientRect())
    if (panel.querySelector('.errorbar path')) {
      const collides = () => {
        const whiskers = errors()
        return labels().some((rect) => whiskers.some((line) => overlaps(rect, line)))
      }
      // Moving a label from the top of the bar to its centre preserves both
      // the actual value and the interval. Long intervals can reach the centre.
      if (collides()) {
        await Plot.restyle(
          box,
          { textposition: 'inside', insidetextanchor: 'middle', constraintext: 'inside' },
          [i],
        )
        if (collides()) await Plot.restyle(box, { insidetextanchor: 'start' }, [i])
        if (collides() && trace.hoverinfo !== 'skip' && trace.hoverinfo !== 'none') {
          // Keep the value in hover when neither position is legible.
          await Plot.restyle(box, { textposition: 'none' }, [i])
        }
        continue
      }
    }
    if (
      trace.texttemplate ||
      trace.hoverinfo === 'skip' ||
      !Array.isArray(trace.text) ||
      !Array.isArray(values) ||
      !values.length ||
      !values.every((v, k) => typeof v === 'number' && matches(String(trace.text[k] ?? ''), v))
    )
      continue
    const overflow = labels().some((r) =>
      horizontal
        ? r.left < bounds.left - 1 || r.right > bounds.right + 1
        : r.top < bounds.top - 1 || r.bottom > bounds.bottom + 1,
    )
    if (!overflow) continue
    const update: any = { texttemplate: '%{' + axis + ':.4~g}' }
    if (typeof trace.hovertemplate === 'string' && !trace.hovertemplate.includes('%{text}'))
      update.hovertemplate = '%{text}<br>' + trace.hovertemplate
    await Plot.restyle(box, update, [i])
  }
}

// Wrap plain captions using their rendered font. Keep formatted labels intact.
function wrapCaption(group: Element, note: any, limit: number) {
  const text = group.querySelector('text.annotation-text')
  if (
    !text ||
    note.textangle ||
    typeof note.text !== 'string' ||
    note.text.length > 4000 ||
    /[<>]/.test(note.text.replace(/<br\s*\/?>/gi, ''))
  )
    return
  const ctx = document.createElement('canvas').getContext('2d')
  if (!ctx) return
  const style = getComputedStyle(text)
  ctx.font = style.fontWeight + ' ' + style.fontSize + ' ' + style.fontFamily
  const lines: string[] = []
  for (const para of note.text.split(/<br\s*\/?>/i)) {
    let line = ''
    for (const word of para.match(/[a-z0-9.,%+\-]+|./giu) || []) {
      if (line && ctx.measureText(line + word).width > limit) {
        lines.push(line.trimEnd())
        line = ''
      }
      line += word
    }
    lines.push(line.trimEnd())
  }
  return lines.join('<br>')
}

// Some figures use numeric annotations anchored to data instead of bar.text.
async function fitWhiskerNotes(Plot, box: HTMLElement, layout: any) {
  if (!layout?.annotations?.length || !box.querySelector('.barlayer .errorbar')) return
  const update: Record<string, number> = {}
  const obstacles: Bounds[] = Array.from(box.querySelectorAll('.barlayer .errorbar path'), (el) =>
    el.getBoundingClientRect(),
  )
  for (const group of box.querySelectorAll('g.annotation[data-index]')) {
    const index = Number(group.getAttribute('data-index'))
    const note = layout.annotations[index]
    if (
      !note ||
      note.showarrow !== false ||
      note.textangle ||
      !/^x\d*$/.test(note.xref || 'x') ||
      !/^y\d*$/.test(note.yref || 'y')
    )
      continue
    if (!/^[\s+−–\d.,eE%-]+$/.test(group.textContent || '')) continue
    const area = boxForTrace(box, { xaxis: note.xref, yaxis: note.yref })
    if (!area) continue
    const { bounds } = area
    const rect = group.getBoundingClientRect()
    const obstacle = obstacles.find((r) => overlaps(rect, r))
    if (!obstacle) continue
    const vertical = obstacle.bottom - obstacle.top > obstacle.right - obstacle.left
    const shifts = vertical
      ? [obstacle.left - rect.right - 5, obstacle.right - rect.left + 5]
      : [obstacle.top - rect.bottom - 5, obstacle.bottom - rect.top + 5]
    for (const shift of shifts) {
      const dx = vertical ? shift : 0,
        dy = vertical ? 0 : shift
      const next = {
        left: rect.left + dx,
        right: rect.right + dx,
        top: rect.top + dy,
        bottom: rect.bottom + dy,
      }
      if (
        next.left < bounds.left ||
        next.right > bounds.right ||
        next.top < bounds.top ||
        next.bottom > bounds.bottom ||
        obstacles.some((o) => overlaps(o, next))
      )
        continue
      const key = vertical ? 'xshift' : 'yshift'
      const current = (box as any).layout.annotations[index][key] || 0
      update['annotations[' + index + '].' + key] = Math.round(current + (vertical ? dx : -dy))
      obstacles.push(next)
      break
    }
  }
  if (Object.keys(update).length) await Plot.relayout(box, update)
}

// Pin paper captions to the preceding row in paper units and offset by the
// real height of the ticks and titles in pixels. Keep the next row clear on
// resize, including a short window where enlarging the chart reduces height.
async function fitRows(Plot, box: HTMLElement, layout: any) {
  const full = (box as any)._fullLayout
  const size = full?._size
  if (!size?.h) return
  const canvas = box.getBoundingClientRect()
  const obstacles = Array.from(
    box.querySelectorAll(
      '.infolayer [class^="g-x"][class$="title"], .xaxislayer-above text, .legend',
    ),
    (el) => {
      // In short dialogs a title can already extend into the next panel.
      // Identify its row by the axis anchor before measuring the space it needs.
      const id = /^g-x(\d*)title$/.exec(el.getAttribute('class') || '')
      const axis = id && full['xaxis' + id[1]]
      const anchor = axis?.side === 'bottom' && /^y(\d*)$/.exec(axis.anchor)
      const row = anchor ? full['yaxis' + anchor[1]]?.domain?.[0] : undefined
      return { rect: el.getBoundingClientRect(), row }
    },
  ).filter(({ rect }) => rect.height > 0)
  const update: Record<string, any> = {}
  const placed: Bounds[] = []
  let needed = 0
  const groups = box.querySelectorAll('g.annotation[data-index]')
  for (const group of groups) {
    const index = Number(group.getAttribute('data-index'))
    const note = layout.annotations[index]
    const gap = rowGap(note, layout)
    if (!gap) continue
    const top = canvas.top + size.t + (1 - gap.above) * size.h
    const bottom = canvas.top + size.t + (1 - gap.below) * size.h
    const rect = group.getBoundingClientRect()
    if (!rect.width) continue
    const key = 'annotations[' + index + '].'
    const dx = Math.min(canvas.right - rect.right - 6, Math.max(canvas.left - rect.left + 6, 0))
    const left = rect.left + dx,
      right = rect.right + dx
    let end = top
    // Shared notes stay below the entire row even when the window is wide
    // enough to fit them between the left and right titles.
    for (const { rect, row } of obstacles) {
      if (row === gap.above || (row === undefined && rect.top >= top - 3 && rect.top < bottom))
        end = Math.max(end, rect.bottom)
    }
    for (const other of placed) {
      if (
        other.left < right + 4 &&
        other.right > left - 4 &&
        other.top >= top &&
        other.top < bottom
      )
        end = Math.max(end, other.bottom)
    }
    const shift = Math.ceil(end - top + 11)
    needed = Math.max(needed, (shift + rect.height + 12) / (gap.above - gap.below))
    update[key + 'y'] = gap.above
    update[key + 'yanchor'] = 'top'
    update[key + 'yshift'] = -shift
    if (Math.abs(dx) > 1)
      update[key + 'xshift'] =
        (Number((box as any).layout.annotations[index].xshift) || 0) + Math.round(dx)
    placed.push({ left, right, top: top + shift, bottom: top + shift + rect.height })
  }
  if (!needed) return
  // Panel headings expressed in local axis coordinates also need a pixel
  // offset. Their original proportional offsets can cross the error bars.
  const highest = Math.max(
    ...Object.keys(full)
      .filter((k) => /^yaxis\d*$/.test(k))
      .map((k) => full[k].domain?.[1] || 0),
  )
  for (const group of groups) {
    const index = Number(group.getAttribute('data-index'))
    const note = layout.annotations[index]
    const axis = /^y(\d*) domain$/.exec(note?.yref)
    if (!axis || note.showarrow !== false || !(note.y > 1)) continue
    const domain = full['yaxis' + axis[1]]?.domain
    if (!domain || domain[1] < highest) continue
    const edge = canvas.top + size.t + (1 - domain[1]) * size.h
    if (edge - group.getBoundingClientRect().bottom < 8) {
      const key = 'annotations[' + index + '].'
      update[key + 'y'] = 1
      update[key + 'yanchor'] = 'bottom'
      update[key + 'yshift'] = 10
    }
  }
  if (needed > size.h) {
    const height = Math.min(2000, Math.ceil(needed + size.t + size.b))
    if (height > box.offsetHeight) {
      box.style.minHeight = height + 'px'
      update.autosize = true
    }
  }
  await Plot.relayout(box, update)
}

// Lay out captions in pixel lanes outside the axes. Paper coordinates alone
// cannot keep a fixed distance from tick labels when the canvas is resized.
async function fitNotes(Plot, box: HTMLElement, layout: any) {
  if (!Array.isArray(layout?.annotations)) return
  const between = layout.annotations.some((note) => rowGap(note, layout))
  const outside = layout.annotations.some(exterior)
  if (!between && !outside) return
  const wrapping: Record<string, string> = {}
  for (const group of box.querySelectorAll('g.annotation[data-index]')) {
    const index = Number(group.getAttribute('data-index'))
    const note = layout.annotations[index]
    if (
      (!exterior(note) && !rowGap(note, layout)) ||
      group.getBoundingClientRect().width <= box.offsetWidth - 12
    )
      continue
    const lines = wrapCaption(group, note, box.offsetWidth - 32)
    if (lines && lines !== note.text) wrapping['annotations[' + index + '].text'] = lines
  }
  if (Object.keys(wrapping).length) await Plot.relayout(box, wrapping)
  if (between) await fitRows(Plot, box, layout)
  if (!outside) return
  const axes = Array.from(box.querySelectorAll('.nsewdrag'), (el) => el.getBoundingClientRect())
  if (!axes.length) return
  const canvas = box.getBoundingClientRect()
  const top = Math.min(...axes.map((r) => r.top))
  const bottom = Math.max(...axes.map((r) => r.bottom))
  const busy: Bounds[] = Array.from(
    box.querySelectorAll(
      '.infolayer .g-gtitle, .infolayer .g-xtitle, .infolayer [class^="g-x"][class$="title"], .xtick text, .xaxislayer-above text, .legend',
    ),
    (e) => e.getBoundingClientRect(),
  ).filter((r) => r.width > 0 && r.height > 0)
  const update: Record<string, any> = {}
  let above = 0,
    below = 0
  for (const group of box.querySelectorAll('g.annotation[data-index]')) {
    const index = Number(group.getAttribute('data-index'))
    const note = layout.annotations[index]
    if (!exterior(note)) continue
    const rect = group.getBoundingClientRect()
    if (!rect.width) continue
    const upper = note.y >= 1
    const edge = upper ? top : bottom
    const current = (box as any).layout.annotations[index].xshift || 0
    const xShift = Math.min(
      canvas.right - rect.right - 6,
      Math.max(canvas.left - rect.left + 6, (Number(note.xshift) || 0) - current),
    )
    const left = rect.left + xShift,
      right = rect.right + xShift
    let space = 8
    for (const b of busy) {
      if (left >= b.right + 4 || right <= b.left - 4) continue
      if (upper && b.top < top) space = Math.max(space, top - b.top + 8)
      if (!upper && b.bottom > bottom) space = Math.max(space, b.bottom - bottom + 8)
    }
    const start = upper ? edge - space - rect.height : edge + space
    busy.push({ left, right, top: start, bottom: start + rect.height })
    if (upper) above = Math.max(above, space + rect.height + 6)
    else below = Math.max(below, space + rect.height + 6)
    const key = 'annotations[' + index + '].'
    update[key + 'y'] = upper ? 1 : 0
    update[key + 'yanchor'] = upper ? 'bottom' : 'top'
    update[key + 'yshift'] = (upper ? 1 : -1) * Math.ceil(space)
    if (Math.abs(xShift) > 1) update[key + 'xshift'] = current + Math.round(xShift)
  }
  if (!Object.keys(update).length) return
  if (above > top - canvas.top) update['margin.t'] = Math.ceil(above)
  if (below > canvas.bottom - bottom) update['margin.b'] = Math.ceil(below)
  await Plot.relayout(box, update)
}

export async function fitFigure(
  Plot,
  box: HTMLElement,
  layout: any,
  traces: any[],
  matches: (s: string, v: number) => boolean,
) {
  if (!box.isConnected || !box.offsetWidth) return
  await fitNotes(Plot, box, layout)
  if (box.isConnected) await fitHorizontalBars(Plot, box, traces)
  if (box.isConnected) await fitBars(Plot, box, traces, matches)
  if (box.isConnected) await fitWhiskerNotes(Plot, box, layout)
}
