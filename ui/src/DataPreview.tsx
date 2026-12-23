import { useEffect, useRef, useState } from 'react'
import {
  AudioWaveform,
  Braces,
  FileSpreadsheet,
  FileText,
  Film,
  Image,
  MapPin,
  Network,
} from 'lucide-react'
import { format, size } from './common'
import { systemText, t } from './i18n'

export function FileIcon({ kind }) {
  const Icon =
    {
      数组: Braces,
      图像: Image,
      音频: AudioWaveform,
      视频: Film,
      文本: FileText,
      空间: MapPin,
      网络: Network,
    }[kind] || FileSpreadsheet
  return <Icon className="accent" />
}

function facts({ meta, preview, rows, columns, duplicates }, file) {
  if (!preview) {
    if (file.kind === '网络')
      return [
        [t('节点', 'Nodes'), meta.nodes],
        [t('边', 'Edges'), meta.edges],
      ]
    if (file.kind === '空间')
      return [
        [t('要素', 'Features'), rows],
        [t('字段', 'Fields'), columns.length],
      ]
    return [
      [t('记录', 'Rows'), rows],
      [t('字段', 'Fields'), columns.length],
      [t('缺失值', 'Missing values'), columns.reduce((s, x) => s + x.missing, 0)],
      [t('重复记录', 'Duplicate rows'), duplicates],
    ]
  }
  const ext = file.path.split('.').pop().toUpperCase()
  const result = [[t('格式', 'Format'), meta.container === 'MAT/HDF5' ? meta.container : ext]]
  if (meta.shape) {
    result.push(
      [t('形状', 'Shape'), meta.shape.map(format).join(' × ') || t('标量', 'Scalar')],
      [t('类型', 'Type'), meta.dtype],
    )
  }
  if (preview.width)
    result.push([t('尺寸', 'Dimensions'), preview.width + ' × ' + preview.height + ' px'])
  if (preview.mode) result.push([t('颜色模式', 'Colour mode'), preview.mode])
  if (preview.codec) result.push([t('编码', 'Codec'), preview.codec])
  if (preview.fps) result.push([t('帧率', 'Frame rate'), format(preview.fps) + ' fps'])
  if (preview.rate)
    result.push(
      [t('采样率', 'Sample rate'), format(preview.rate) + ' Hz'],
      [t('声道', 'Channels'), preview.channels],
    )
  if (preview.rate || preview.seconds)
    result.push([
      t('时长', 'Duration'),
      format(preview.seconds ?? preview.frames / preview.rate) + ' s',
    ])
  result.push([t('文件大小', 'File size'), size(file.size)])
  return result
}

type Range = [number, number] | null

function Waveform({ view }) {
  const [channel, setChannel] = useState(0)
  const [cursor, setCursor] = useState(-1)
  const data: Range[] = view.waves[channel]
  const values = data.flat().filter((v): v is number => v !== null)
  const low = Math.min(...values),
    high = Math.max(...values)
  const y = (value: number) => (high === low ? 80 : 155 - ((value - low) / (high - low)) * 150)
  let line = '',
    peaks = ''
  data.forEach((pair, i) => {
    if (!pair) return
    const [min, max] = pair
    line += (data[i - 1] ? 'L' : 'M') + i + ' ' + y(min / 2 + max / 2)
    peaks += 'M' + i + ' ' + y(min) + 'V' + y(max)
  })
  const title = view.rate ? t('音频波形', 'Audio waveform') : t('序列波形', 'Signal waveform')
  const interval = data[cursor]
  const start = Math.floor((cursor * view.count) / data.length)
  const end = Math.floor(((cursor + 1) * view.count) / data.length)
  const selection = interval
    ? view.rate
      ? format(start / view.rate) + ' – ' + format(end / view.rate) + ' s'
      : t('索引 ', 'Index ') + format(start) + (end > start + 1 ? ' – ' + format(end - 1) : '')
    : view.rate
      ? (view.count < view.frames ? t('前 ', 'First ') : '') + format(view.count / view.rate) + ' s'
      : format(view.count) + t(' 个采样点', ' samples')
  return (
    <section>
      <div className="row spread gap-2 mb-3 flex-wrap">
        <h3>{title}</h3>
        {view.channels > 1 && (
          <select
            className="shrinkSelect"
            aria-label={t('声道', 'Channel')}
            value={channel}
            onChange={(e) => setChannel(+e.target.value)}
          >
            {view.waves.map((_, i) => (
              <option value={i} key={i}>
                {t('声道 ', 'Channel ')}
                {i + 1}
              </option>
            ))}
          </select>
        )}
      </div>
      {values.length ? (
        <>
          <svg
            className="sourceWave"
            viewBox={'-1 0 ' + (data.length + 1) + ' 160'}
            role="img"
            aria-label={title}
            preserveAspectRatio="none"
            onPointerMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect()
              const x = ((e.clientX - rect.left) / rect.width) * (data.length + 1)
              setCursor(Math.max(0, Math.min(data.length - 1, Math.round(x - 1))))
            }}
            onPointerLeave={() => setCursor(-1)}
          >
            {low <= 0 && high >= 0 && (
              <line x1="0" x2={data.length} y1={y(0)} y2={y(0)} stroke="#c7d4df" />
            )}
            <path
              d={line + peaks}
              vectorEffect="non-scaling-stroke"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              fill="none"
            />
            {interval && (
              <line
                x1={cursor}
                x2={cursor}
                y2="160"
                vectorEffect="non-scaling-stroke"
                stroke="var(--ink)"
              />
            )}
          </svg>
          <div className="row spread flex-wrap mt-2">
            <small>
              {selection}
              {view.channels > view.waves.length &&
                t(' · 仅预览前 8 个声道', ' · First 8 channels only')}
            </small>
            <small>
              {interval ? t('区间取值 ', 'Interval values ') : t('范围 ', 'Range ')}
              {format(interval?.[0] ?? low)} – {format(interval?.[1] ?? high)}
            </small>
          </div>
        </>
      ) : (
        <p className="muted">{t('没有可显示的数值。', 'No numeric values to display.')}</p>
      )}
    </section>
  )
}

function Matrix({ view, shape }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [point, setPoint] = useState('')
  const { rows, cols, values } = view
  const numbers = values.flat().filter((v) => v != null)
  const low = Math.min(...numbers),
    high = Math.max(...numbers)
  const sampled = rows.length < shape.at(-2) || cols.length < shape.at(-1)
  const title = t('矩阵热图', 'Matrix heatmap')
  useEffect(() => {
    const ctx = canvas.current?.getContext('2d')
    if (!ctx) return
    values.forEach((row, i) =>
      row.forEach((v, j) => {
        const amount = high === low ? 0.5 : (v - low) / (high - low)
        ctx.fillStyle = v == null ? '#d4d9de' : 'hsl(211, 34%,' + (96 - 74 * amount) + '%)'
        ctx.fillRect(j, i, 1, 1)
      }),
    )
  }, [values, low, high])
  function locate(event) {
    const rect = event.currentTarget.getBoundingClientRect()
    const i = Math.floor(((event.clientY - rect.top) / rect.height) * rows.length)
    const j = Math.floor(((event.clientX - rect.left) / rect.width) * cols.length)
    if (rows[i] != null && cols[j] != null)
      setPoint(
        '[' + [...view.indices, rows[i], cols[j]].join(', ') + '] = ' + (values[i][j] ?? '—'),
      )
  }
  return (
    <section>
      <div className="row spread mb-3 flex-wrap gap-2">
        <h3>{title}</h3>
        {numbers.length > 0 && (
          <small className="row gap-2">
            {format(low)} <span className="sourceScale" /> {format(high)}
          </small>
        )}
      </div>
      <canvas
        ref={canvas}
        role="img"
        aria-label={title}
        width={cols.length}
        height={rows.length}
        onPointerMove={locate}
        onPointerLeave={() => setPoint('')}
        className="sourceMatrix"
      />
      <div className="row spread mt-2 flex-wrap">
        <small>
          {sampled && t('等距采样 ', 'Sampled ')}
          {rows.length} × {cols.length}
          {numbers.length < rows.length * cols.length &&
            t(' · 灰色为非有限值', ' · Grey indicates non-finite values')}
        </small>
        <small>{point || t('悬停查看坐标与数值', 'Hover for coordinates and values')}</small>
      </div>
    </section>
  )
}

export function DataPreview({ data, file, setIndices }) {
  const { meta, preview: view } = data
  return (
    <>
      <dl className="sourceFacts">
        {facts(data, file).map(([key, value]) => (
          <div key={key}>
            <dt>{key}</dt>
            <dd>{format(value)}</dd>
          </div>
        ))}
      </dl>
      {view && (
        <div className="sourcePreview">
          {!!view.indices?.length && (
            <form
              className="row gap-3 flex-wrap mb-4"
              onSubmit={(e) => {
                e.preventDefault()
                setIndices(Array.from(new FormData(e.currentTarget).values(), Number))
              }}
            >
              {view.indices.map((n, i) => (
                <label key={i}>
                  {t('轴 ', 'Axis ')}
                  {i + 1}{' '}
                  <input
                    name={'axis' + i}
                    type="number"
                    defaultValue={n}
                    min="0"
                    max={meta.shape[i] - 1}
                    required
                  />
                  <small> / {meta.shape[i] - 1}</small>
                </label>
              ))}
              <button className="outline">{t('查看切片', 'View slice')}</button>
              <small>{t('索引从 0 开始，仅影响预览', 'Zero-based indices, preview only')}</small>
            </form>
          )}
          {view.magnitude && <small>{t('复数按模长显示', 'Showing complex magnitudes')}</small>}
          {view.waves && <Waveform view={view} />}
          {view.kind === 'matrix' && <Matrix view={view} shape={meta.shape} />}
          {view.kind === 'scalar' && (
            <h3>
              {t('数值 ', 'Value ')}
              {view.value}
            </h3>
          )}
          {view.kind === 'empty' && <p className="muted">{t('数组为空', 'Empty array')}</p>}
          {view.kind === 'values' && (
            <>
              <h3>{t('内容节选', 'Excerpt')}</h3>
              <p className="sourceText">{view.values.join('\n')}</p>
            </>
          )}
          {view.fields && (
            <>
              <h3>{t('结构体字段', 'Structure fields')}</h3>
              <p>{view.fields.join(' · ')}</p>
            </>
          )}
          {view.kind === 'structure' && (
            <p className="muted">
              {systemText(meta.skip_preview) ||
                t('仅预览变量结构。', 'Showing variable structure only.')}
            </p>
          )}
          {view.kind === 'text' && (
            <>
              <h3>{view.partial ? t('内容节选', 'Excerpt') : t('文本内容', 'Text')}</h3>
              <p className="sourceText">
                {view.text ||
                  (view.limited
                    ? t(
                        '文档过大，仅显示文件信息。',
                        'This document is too large for a text preview.',
                      )
                    : t('没有可预览的文字。', 'No text available for preview.'))}
              </p>
            </>
          )}
          {['image', 'video'].includes(view.kind) && (
            <>
              <h3 className="mb-3">
                {view.kind === 'image'
                  ? t('图像预览', 'Image preview')
                  : t('视频首帧', 'First video frame')}
              </h3>
              {view.url ? (
                <img src={view.url} alt={file.path} />
              ) : (
                <p className="muted">
                  {t(
                    '无法生成缩略图，仅显示文件信息。',
                    'Thumbnail unavailable. Showing file details only.',
                  )}
                </p>
              )}
            </>
          )}
          {meta.container === 'MAT/HDF5' && (
            <p className="muted mt-3">
              {t(
                '按文件存储顺序显示，可能与 MATLAB 中的轴顺序不同。',
                'Axes follow file storage order and may differ from the order in MATLAB.',
              )}
            </p>
          )}
          {meta.variables && (
            <details className="mt-4">
              <summary>
                {t('变量目录 · ', 'Variables · ')}
                {meta.variable_count}
              </summary>
              {meta.variables.map((v) => (
                <p key={v.name}>
                  {v.name}　{v.shape.join(' × ') || t('标量', 'Scalar')}　{v.dtype}
                </p>
              ))}
              {meta.catalog_note && <small>{systemText(meta.catalog_note)}</small>}
            </details>
          )}
        </div>
      )}
    </>
  )
}
