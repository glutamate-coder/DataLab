import { t, english, systemText } from './i18n'
import { useEffect, useRef, useState } from 'react'
import { ChevronRight, FileText, FolderLock, ScanLine } from 'lucide-react'
import { api, format, Modal, scopeLabel, structuresOnly, useLab } from './common'

function InputFile({ data }) {
  const fields = Object.keys(data.columns || {})
  const totalFields = data.field_count ?? fields.length
  const fieldLabel = (name: string) => {
    const detail = data.columns[name]
    const type = typeof detail === 'string' ? detail : (detail?.type ?? detail?.dtype)
    return type ? name + ' (' + systemText(type) + ')' : name
  }
  const meta = data.meta || {}
  const count = data.records?.length || 0
  const shape = meta.shape?.join?.(' × ')
  const variables = meta.variables || []
  const properties = [
    systemText(data.kind),
    meta.container,
    shape,
    meta.dtype,
    meta.width && meta.height ? meta.width + ' × ' + meta.height : null,
    meta.fps ? format(meta.fps) + t(' 帧/秒', ' fps') : null,
    meta.mode,
    meta.channels ? meta.channels + t(' 声道', ' channels') : null,
    meta.sampleRate ? format(meta.sampleRate) + ' Hz' : null,
    meta.frames ? format(meta.frames) + t(' 帧', ' frames') : null,
  ]
  return (
    <div className="inputFile">
      <div className="row gap-2 spread">
        <b>
          {data.name}
          {data.key && ' / ' + data.key}
        </b>
        <small className={count ? 'text-amber-800' : 'accent'}>
          {data.preview_only
            ? t('只发结构', 'Structure only')
            : count
              ? t(
                  '样例 ' + format(count) + ' 行',
                  format(count) + (count === 1 ? ' sample row' : ' sample rows'),
                )
              : t('不附加记录', 'No rows shared')}
        </small>
      </div>
      {data.preview_only ? (
        <>
          <p>{properties.filter(Boolean).join(' · ')}</p>
          {!!meta.fields?.length && (
            <p>
              {t('结构体字段', 'Struct fields')}　{meta.fields.join(t('、', ', '))}
            </p>
          )}
          {meta.axes && <p className="muted">{systemText(meta.axes)}</p>}
          {meta.skip_preview && <p className="muted">{systemText(meta.skip_preview)}</p>}
          {variables.length > 0 && (
            <details>
              <summary>
                {t('变量目录 ·', 'Variables ·')} {variables.length} /{' '}
                {meta.variable_count ?? variables.length}
                {t(' 项', '')}
              </summary>
              <div className="inputVariables">
                {variables.map((item) => (
                  <div key={item.name}>
                    <b>{item.name}</b>
                    <span>{item.shape?.join(' × ') || t('标量', 'Scalar')}</span>
                    <small>{item.dtype}</small>
                  </div>
                ))}
              </div>
            </details>
          )}
          <p>
            {t(
              '整份文件在本机处理，原始序列和媒体内容留在本机。',
              'The full file is processed locally. Raw samples and media stay on this device.',
            )}
          </p>
        </>
      ) : (
        <>
          <p>
            {format(data.rows)} {t('行', data.rows === 1 ? 'row' : 'rows')} · {format(totalFields)}{' '}
            {t('个字段', totalFields === 1 ? 'field' : 'fields')}
            {totalFields > fields.length && (
              <span className="accent">
                {t(
                  ' · 初始提供 ' + format(fields.length) + ' 个字段，AI 可按需查阅其余字段。',
                  ' · ' +
                    format(fields.length) +
                    ' included initially. AI can look up other fields as needed.',
                )}
              </span>
            )}
          </p>
          <p className="muted">
            {fields.slice(0, 8).map(fieldLabel).join(t('、', ', '))}
            {fields.length > 8 && t(' 等', ' …')}
          </p>
          {fields.length > 8 && (
            <details>
              <summary>{t('查看随附字段与类型', 'View included fields and types')}</summary>
              <p className="inputFieldList">{fields.map(fieldLabel).join(t('、', ', '))}</p>
            </details>
          )}
          {count > 0 && <SampleRows data={data} />}
        </>
      )}
    </div>
  )
}

function SampleRows({ data }) {
  const rows: Record<string, unknown>[] = data.records
  const fields = Array.from(new Set(rows.flatMap((row) => Object.keys(row))))
  return (
    <>
      {fields.length > 8 && (
        <p className="sampleColumnHint">
          {t(
            '样例包含 ' + format(fields.length) + ' 列，请横向滚动核对全部内容。',
            'The sample includes ' +
              format(fields.length) +
              ' columns. Scroll horizontally to review them all.',
          )}
        </p>
      )}
      <div className="tableWrap localSampleRows" tabIndex={0} role="region" aria-label={data.name}>
        <table>
          <thead>
            <tr>
              {fields.map((field) => (
                <th key={field} scope="col">
                  {field}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i}>
                {fields.map((field) => {
                  const value = row[field]
                  return (
                    <td key={field}>
                      {typeof value === 'string' && value ? value : JSON.stringify(value)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

// A token belongs to exactly one local preview. Never show it in the JSON or retain it in a draft.
function parsePreview(response, requested = false) {
  const { sample_token, ...ctx } = response
  const valid =
    requested &&
    typeof sample_token === 'string' &&
    sample_token &&
    ctx.record_scope === 'sample' &&
    ctx.datasets.some((d) => d.records?.length) &&
    ctx.datasets.every(
      (d) => !d.records || (!d.preview_only && Array.isArray(d.records) && d.records.length <= 8),
    )
  if (valid) return { ctx, token: sample_token }
  ctx.record_scope = 'summary'
  ctx.datasets = ctx.datasets.map(({ records, ...data }) => data)
  return { ctx, token: undefined }
}

function SharingSummary({ cfg, sampling }) {
  return (
    <div className="sharingSummary">
      <section>
        <h3>
          {cfg.enabled
            ? t('发给模型', 'Shared with the model')
            : t('启用模型后可发送', 'If a model is enabled')}
        </h3>
        <p>
          <b>{scopeLabel.summary}</b>
          {sampling
            ? t('，以及下方确认的样例。', ' plus the sample rows you approve below.')
            : t('，默认不附加表格记录。', '. No table rows by default.')}
          {t(
            '分析请求会附带项目环境的 Python 版本、包名和版本号，也可能发送问题、已确认的背景、字段说明和相关结果。',
            ' Analysis requests include the project’s Python version, package names and versions. They may also include questions, confirmed notes, field definitions and relevant results.',
          )}
        </p>
        <p>
          {!cfg.documents
            ? t('参考资料原文共享已关闭。', 'Reference sharing is off.')
            : cfg.document_images
              ? t(
                  '生成方案时可附带相关原文和内嵌图片。',
                  'Plans may include relevant passages and embedded images.',
                )
              : t(
                  '可按需发送相关资料文字，不含图片。',
                  'Relevant passages may be shared. Images stay local.',
                )}
          {cfg.documents &&
            cfg.document_images &&
            t('探索时仅按需发送相关文字，不附带图片。', ' Exploration shares relevant text only.')}
        </p>
      </section>
      <section>
        <h3>{t('留在本机', 'Kept on this device')}</h3>
        <p>
          {sampling
            ? t(
                '原始数据文件、样例以外的表格记录、数组和媒体内容。',
                'Source data files, all other table rows, array values and media content.',
              )
            : t(
                '原始数据文件、逐行记录、数组和媒体内容。',
                'Source data files, individual rows, array values and media content.',
              )}
        </p>
        <p>
          {t(
            '探索时在本机计算，向模型返回统计结果。',
            'Exploration runs locally and returns summaries to the model.',
          )}
          {cfg.documents &&
            t(
              '所选输入及其相同副本不作为参考资料发送。',
              ' Selected inputs and identical copies are excluded from references.',
            )}
        </p>
      </section>
    </div>
  )
}

export function InputReview({
  question,
  submit,
}: {
  question: string
  submit: (sampleToken?: string) => void
}) {
  const { p, cfg, task } = useLab()
  const [preview, setPreview] = useState<any>()
  const [raw, showRaw] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const trigger = useRef<HTMLButtonElement>(null)
  const review = useRef<HTMLDivElement>(null)
  const request = useRef(0)
  const native = structuresOnly(p.files, p.selected)
  const label = !cfg.enabled
    ? t('模型未启用', 'Model off')
    : native
      ? t('数组和媒体只发结构', 'Arrays and media · Structure only')
      : t('默认仅字段与统计摘要', 'Fields and summaries by default')
  const scopeKey = JSON.stringify([
    p.instance,
    p.selected,
    p.files.map((f) => [f.path, f.mtime, f.size]),
    cfg.enabled,
    cfg.url,
    cfg.model,
    cfg.documents,
    cfg.document_images,
    cfg.language,
    question,
  ])
  const active = preview?.key === scopeKey ? preview : null
  const sample = active?.sample
  const ctx = sample?.ctx || active?.summary
  const canSubmit = cfg.enabled && !!question.trim()
  const allowSample = canSubmit && !native && ctx?.datasets.some((d) => !d.preview_only)
  const close = () => {
    request.current++
    setLoading(false)
    setError('')
    showRaw(false)
    setPreview(undefined)
  }
  useEffect(() => {
    close()
    return () => {
      request.current++
    }
  }, [scopeKey])
  const open = () => {
    const ticket = ++request.current
    task(t('生成本地预览', 'Preparing local preview'), async () => {
      const data = await api('context', { query: question, instance: p.instance })
      if (ticket === request.current) setPreview({ summary: parsePreview(data).ctx, key: scopeKey })
    })
  }
  const seeSample = async () => {
    const ticket = ++request.current
    setLoading(true)
    setError('')
    try {
      const data = await api('context', {
        query: question,
        instance: p.instance,
        preview_sample: true,
      })
      if (ticket !== request.current) return
      const sample = parsePreview(data, true)
      if (!sample.token) {
        setError(
          systemText(sample.ctx.record_notice) ||
            t(
              '本次没有可附带的样例，可以只用摘要生成方案。',
              'No sample rows are available. You can create the plan with summaries only.',
            ),
        )
        return
      }
      showRaw(false)
      setPreview({ ...active, sample })
    } catch (e: any) {
      if (ticket === request.current) setError(e.message)
    } finally {
      if (ticket === request.current) setLoading(false)
    }
  }
  const back = () => {
    showRaw(false)
    setPreview({ ...active, sample: undefined })
  }
  const create = (token?: string) => {
    close()
    submit(token)
  }
  const visible = !!active
  useEffect(() => {
    if (!visible) return
    const dialog = review.current?.closest<HTMLElement>('[role="dialog"]')
    if (!dialog) return
    const previous = trigger.current
    dialog.querySelector('button')?.focus()
    const handleKey = (e: KeyboardEvent) => {
      if (e.isComposing || document.querySelector('.error, .overlay.high')) return
      if (e.key === 'Escape') close()
      if (e.key !== 'Tab') return
      const items = [
        ...dialog.querySelectorAll<HTMLElement>('button:not(:disabled),summary,[tabindex="0"]'),
      ].filter((el) => el.getClientRects().length)
      const first = items[0]
      const last = items[items.length - 1]
      if (!dialog.contains(document.activeElement)) {
        e.preventDefault()
        ;(e.shiftKey ? last : first)?.focus()
      } else if (e.shiftKey && document.activeElement === first) {
        e.preventDefault()
        last?.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first?.focus()
      }
    }
    // Disabling a loading button can move keyboard focus to the document.
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('keydown', handleKey)
      previous?.focus({ preventScroll: true })
    }
  }, [visible])
  useEffect(() => {
    if (!visible) return
    const root = review.current
    root?.closest('.modalbody')?.scrollTo(0, 0)
    root?.querySelector<HTMLElement>('.reviewBack,.reviewSample')?.focus({ preventScroll: true })
  }, [visible, !!sample])
  const joins = Object.keys(ctx?.possibleJoins || {})
  return (
    <>
      <div className="inputReviewLink">
        <small>{label}</small>
        <button
          ref={trigger}
          className="link"
          title={t('预览字段关联与模型输入', 'Preview field matches and model input')}
          onClick={open}
        >
          <ScanLine size={14} /> {t('预览模型输入', 'Preview model input')}
        </button>
      </div>
      {ctx && (
        <Modal wide title={t('预览模型输入', 'Preview model input')} close={close}>
          <div className="inputReview" ref={review}>
            <div className="row gap-2 spread flex-wrap">
              <div className="row gap-2 muted text-sm">
                <FolderLock size={16} />
                {t('本机预览，不调用模型', 'Local preview · No model call')}
              </div>
              {!sample && canSubmit && (
                <div className="row flex-wrap gap-3">
                  {allowSample && (
                    <button className="link reviewSample" disabled={loading} onClick={seeSample}>
                      {loading
                        ? t('正在读取样例…', 'Loading sample…')
                        : t('查看本次样例', 'Preview sample rows')}
                    </button>
                  )}
                  <button className="outline" disabled={loading} onClick={() => create()}>
                    {t('仅用摘要，生成方案', 'Create plan with summaries only')}{' '}
                    <ChevronRight size={14} />
                  </button>
                </div>
              )}
              {sample && (
                <button className="link reviewBack" onClick={back}>
                  {t('取消样例', 'Remove sample')}
                </button>
              )}
            </div>
            {error && (
              <p role="alert" className="warning">
                {error}
              </p>
            )}
            <SharingSummary cfg={cfg} sampling={!!sample} />
            {sample && (
              <div className="sampleNotice">
                <h3>{t('仅本次方案可附带的样例', 'Sample rows for this plan only')}</h3>
                <p>
                  {t(
                    '每张表最多取前 8 行，小表可能整表发送。请核对敏感信息。确认后仅首次方案请求附带样例。',
                    'Up to 8 rows per table. Small tables may be shared in full. Review sensitive values first. Only the initial plan request includes confirmed samples.',
                  )}
                </p>
              </div>
            )}
            <div className="inputFiles" key={sample ? 'sample' : 'summary'}>
              {ctx.datasets.map((data, i) => (
                <InputFile key={i} data={data} />
              ))}
            </div>
            {sample && (
              <div className="end gap-3 flex-wrap sampleActions">
                <button className="outline" onClick={back}>
                  {t('取消', 'Cancel')}
                </button>
                <button className="primary" onClick={() => create(sample.token)}>
                  {t('仅本次附带样例，生成方案', 'Include samples for this plan only')}
                  <ChevronRight size={14} />
                </button>
              </div>
            )}
            {joins.length > 0 && (
              <p>
                {t('同名字段', 'Fields with matching names')}　
                {joins.slice(0, 12).join(t('、', ', '))}
                {joins.length > 12 && t(' 等', ' …')}
                {t(
                  '。是否可以关联需核对字段含义。',
                  '. Check field definitions before joining data.',
                )}
              </p>
            )}
            {ctx.documents?.length > 0 && (
              <details>
                <summary>
                  {t('当前匹配的参考片段 ·', 'Matching excerpts ·')} {ctx.documents.length}
                  {english() ? '' : ' 项'}
                </summary>
                {ctx.documents.map((d, i) => (
                  <div key={i} className="inputSource">
                    <b>
                      <FileText size={14} />
                      {d.name} · {d.location}
                    </b>
                    <p>{d.text}</p>
                  </div>
                ))}
              </details>
            )}
            <details
              key={sample ? 'raw-sample' : 'raw-summary'}
              onToggle={(e) => showRaw(e.currentTarget.open)}
            >
              <summary>{t('查看本次预览的完整内容（JSON）', 'View full preview (JSON)')}</summary>
              {raw && <pre>{JSON.stringify(ctx, null, 2)}</pre>}
            </details>
          </div>
        </Modal>
      )}
    </>
  )
}
