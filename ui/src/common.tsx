import { t, systemText, english } from './i18n'
import { useState, useMemo, useContext, createContext } from 'react'
import { ArrowDownUp, Check, CircleDashed, ChevronRight, X, PackageOpen } from 'lucide-react'
import {
  useReactTable,
  getCoreRowModel,
  getSortedRowModel,
  flexRender,
} from '@tanstack/react-table'
import Markdown from 'react-markdown'

declare global {
  interface Window {
    pywebview: any
  }
}
export const AppCtx = createContext<any>(null)
export const useLab = () => useContext(AppCtx)
export async function api(cmd: string, args: any = {}) {
  const r = await window.pywebview.api.call(cmd, args)
  if (!r.ok) throw Error(systemText(r.error))
  return r.data
}
export const scopeLabel = {
  get summary() {
    return t('结构与统计摘要', 'Structure and statistics')
  },
  get sample() {
    return t('摘要和前 8 行样例', 'Summary and first 8 rows')
  },
  get full() {
    return t('完整表格记录', 'All table rows')
  },
}

export function structuresOnly(files, inputs) {
  const kinds = new Map<string, string>(files.map((f) => [f.path, f.kind]))
  return (
    !!inputs?.length &&
    inputs.every((x) => ['数组', '图像', '音频', '视频'].includes(kinds.get(x.path) || ''))
  )
}

export function attemptedScope(scope, attempted) {
  if (!scope || !attempted || attempted === scope) return ''
  return (
    t('此前也尝试提交过', 'A previous attempt also included ') +
    scopeLabel[attempted] +
    t('。', '.')
  )
}

export function metricLabel(key: string, value: unknown) {
  if (typeof value !== 'number') return format(value)
  if (/^p\s*值?$/i.test(key) && value >= 0 && value < 0.001) return '< 0.001'
  return Math.abs(value) >= 0.01 && !Number.isInteger(value)
    ? String(+value.toFixed(3))
    : format(value)
}

export function primaryMetric(metrics, preferred?: string) {
  const numbers = Object.entries(metrics || {}).filter(([, v]) => typeof v === 'number')
  return (
    numbers.find(([key]) => key === preferred) ||
    numbers.find(([key]) => !/(人数|数量|样本量|试次|行数|记录数|^n$)/i.test(key)) ||
    numbers[0]
  )
}

export const format = (v: any) =>
  v == null
    ? '—'
    : typeof v === 'number'
      ? Number.isInteger(v)
        ? v.toLocaleString('en-US')
        : Math.abs(v) < 0.0001
          ? v.toExponential(3)
          : String(+v.toFixed(5))
      : String(v)
export const filename = (s: string) => s?.split(/[/\\]/).pop()
export const size = (v: number) =>
  v > 1048576
    ? (v / 1048576).toFixed(1) + ' MB'
    : v > 1024
      ? Math.round(v / 1024) + ' KB'
      : v + ' B'
export const running = (n) => ['planning', 'queued', 'running'].includes(n?.status)
export const label = (s: string, max = 12) => (s?.length > max ? s.slice(0, max - 1) + '…' : s)
export const statuses = {
  get planning() {
    return t('设计中', 'Planning')
  },
  get waiting() {
    return t('待答复', 'Needs input')
  },
  get outlined() {
    return t('已有大纲', 'Outline ready')
  },
  get queued() {
    return t('启动中', 'Starting')
  },
  get draft() {
    return t('草稿', 'Draft')
  },
  get pending() {
    return t('待确认', 'Review')
  },
  get running() {
    return t('执行中', 'Running')
  },
  get done() {
    return t('已完成', 'Complete')
  },
  get failed() {
    return t('失败', 'Failed')
  },
  get skipped() {
    return t('未执行', 'Skipped')
  },
  get cancelled() {
    return t('已取消', 'Cancelled')
  },
}
export function Status({ node }) {
  return (
    <span className={'tag ' + node.status}>
      {node.status === 'done' ? <Check size={12} /> : <CircleDashed size={12} />}
      {statuses[node.status]}
    </span>
  )
}
export function Modal({ title, children, close, wide = false }) {
  return (
    <div
      className="overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close()
      }}
    >
      <div role="dialog" className={'modal ' + (wide ? 'wide' : '')}>
        <div className="modalTop">
          <h2>{title}</h2>
          <button title={t('关闭', 'Close')} className="icon" onClick={close}>
            <X />
          </button>
        </div>
        <div className="modalbody">{children}</div>
      </div>
    </div>
  )
}
export function Empty({ children }) {
  return (
    <div className="empty">
      <PackageOpen size={29} />
      <p>{children}</p>
    </div>
  )
}
export function Md({ children, userMessage = false }) {
  return (
    <div className="md">
      <Markdown
        disallowedElements={userMessage ? [] : ['pre']}
        components={{ a: ({ children }) => <span>{children}</span>, img: () => null }}
      >
        {String(children || '')}
      </Markdown>
    </div>
  )
}
export function Grid({ data, choose = null as any, focus = '', mark = '', max = 360 }) {
  const cols = useMemo(
    () =>
      Object.keys(data?.[0] || {}).map((name) => ({
        id: name,
        accessorFn: (r: any) => r[name],
        header: name,
        cell: (c) => format(c.getValue()),
      })),
    [data],
  )
  const table = useReactTable({
    data: data || [],
    columns: cols,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  })
  if (!data?.length) return <Empty>{t('暂无可显示的记录', 'No rows to display')}</Empty>
  return (
    <div className="tableWrap" style={{ maxHeight: max }}>
      <table>
        <thead>
          {table.getHeaderGroups().map((g) => (
            <tr key={g.id}>
              {g.headers.map((h) => (
                <th key={h.id} className={focus === h.id ? 'highlight' : ''}>
                  <div className="row gap-2">
                    <button onClick={() => (choose ? choose(h.id) : h.column.toggleSorting())}>
                      {h.id}
                    </button>
                    <button
                      title={t('排序当前页', 'Sort this page')}
                      onClick={h.column.getToggleSortingHandler()}
                    >
                      <ArrowDownUp size={12} />
                    </button>
                  </div>
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((r) => (
            <tr
              key={r.id}
              className={mark && Object.values(r.original as any).includes(mark) ? 'highlight' : ''}
            >
              {r.getVisibleCells().map((c) => (
                <td
                  key={c.id}
                  title={String(c.getValue() ?? '')}
                  className={focus === c.column.id ? 'highlight' : ''}
                >
                  {flexRender(c.column.columnDef.cell, c.getContext())}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
export function Field({ label, children, hint = '' }) {
  return (
    <label className="field">
      <strong>{label}</strong>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}
export function Fold({ name, children, initial = true, action = null as any }) {
  const [open, set] = useState(initial)
  return (
    <section className="fold">
      <div className="sectionlabel">
        <button className="row gap-1" onClick={() => set(!open)}>
          <ChevronRight size={14} style={{ transform: open ? 'rotate(90deg)' : '' }} />
          {name}
        </button>
        {action}
      </div>
      {open && children}
    </section>
  )
}
