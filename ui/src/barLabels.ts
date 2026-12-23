// Plotly rotates inside text automatically when a segment is just narrower
// than its label. Keep the value horizontal and let Plotly scale it to fit.
export async function fitHorizontalBars(Plot, box: HTMLElement, traces: any[]) {
  if (!box.querySelector('.barlayer .bartext-inside')) return
  const horizontal: number[] = []
  const data = (box as any)._fullData || traces
  for (const [index, trace] of data.entries()) {
    if (trace.type !== 'bar' || trace.orientation !== 'h' || trace.visible !== true) continue
    if (trace.textposition === 'outside' || trace.textposition === 'none') continue
    if (trace.textangle === 'auto') horizontal.push(index)
  }
  if (!horizontal.length) return
  const tweaks: Record<string, unknown> = { textangle: 0 }
  // The tooltip can be shifted sideways, so avoid an arrow pointing to
  // another segment. Leave custom hover styling and unified tooltips alone.
  const layout = (box as any)._fullLayout
  if (
    layout?.hovermode === 'closest' &&
    ['stack', 'relative'].includes(layout.barmode) &&
    !(box as any).layout.hoverlabel &&
    horizontal.every((i) => !traces[i].hoverlabel)
  ) {
    tweaks['hoverlabel.showarrow'] = false
    tweaks['hoverlabel.bgcolor'] = 'white'
    tweaks['hoverlabel.font.color'] = '#243b47'
    tweaks['hoverlabel.bordercolor'] = horizontal.map((i) => {
      const color = data[i].marker?.color
      return typeof color === 'string' ? color : '#526471'
    })
  }
  await Plot.restyle(box, tweaks, horizontal)
}

// A horizontal bar's tooltip is anchored at its endpoint, exactly where
// Plotly places the value. Keep the native tooltip on the same row,
// shifted to the nearest free interval between the visible labels.
export function installBarHover(box: HTMLElement) {
  const graph = box as any
  const hover = ({ points }) => {
    const tip = box.querySelector<SVGGElement>('.hoverlayer .hovertext')
    if (!tip) return
    tip.style.translate = ''
    const trace = points?.length === 1 && points[0].fullData
    if (trace?.type !== 'bar' || trace.orientation !== 'h') return
    const panel = trace.xaxis + trace.yaxis
    if (!/^x\d*y\d*$/.test(panel)) return
    const area = box
      .querySelector('.nsewdrag[data-subplot="' + panel + '"]')
      ?.getBoundingClientRect()
    if (!area) return
    const bounds = tip.getBoundingClientRect()
    const labels = Array.from(box.querySelectorAll('.subplot.' + panel + ' .bartext'), (e) =>
      e.getBoundingClientRect(),
    )
      .filter(
        (rect) => rect.width > 0 && rect.bottom > bounds.top - 3 && rect.top < bounds.bottom + 3,
      )
      .sort((a, b) => a.left - b.left)
    if (!labels.some((r) => r.right > bounds.left - 3 && r.left < bounds.right + 3)) return

    let left = area.left,
      shift = Infinity
    const consider = (edge: number) => {
      if (edge - left < bounds.width) return
      const next = Math.max(left, Math.min(edge - bounds.width, bounds.left)) - bounds.left
      if (Math.abs(next) < Math.abs(shift)) shift = next
    }
    for (const r of labels) {
      consider(r.left - 6)
      left = Math.max(left, r.right + 6)
    }
    consider(area.right)
    if (Number.isFinite(shift)) tip.style.translate = shift + 'px'
  }
  graph.on('plotly_hover', hover)
  return () => graph.removeListener?.('plotly_hover', hover)
}
