import { t, english, systemText } from './i18n'
import { useEffect, useState } from 'react'
import { api, Modal, useLab, size } from './common'

export function OutputPicker({ item, run, onResolved }) {
  const { p, task } = useLab()
  const ports = item.output.ports
  const [port, choose] = useState(ports.rows ? 'rows' : Object.keys(ports)[0])
  const [resolution, set] = useState<any>()
  const args = {
    ref: { run_id: run.id, op_id: item.id, port },
    instance: p.instance,
  }
  const [restored, refresh] = useState(0)
  useEffect(() => {
    let active = true
    set(null)
    onResolved(null)
    api('resolveOutput', args)
      .then((v) => {
        if (!active) return
        set(v)
        if (v.state === 'ready') onResolved(args.ref)
      })
      .catch((e) => {
        if (active) set({ state: 'unavailable', reason: e.message })
      })
    return () => {
      active = false
    }
  }, [run.id, item.id, port, restored])
  const meta = ports[port]
  return (
    <>
      {Object.keys(ports).length > 1 && (
        <select
          aria-label={t('选择输出表', 'Choose an output table')}
          value={port}
          onChange={(e) => choose(e.target.value)}
        >
          {Object.keys(ports).map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      )}
      <p className="my-3">
        {meta.rows.toLocaleString()} {t('行', meta.rows === 1 ? 'row' : 'rows')} ·{' '}
        {meta.columns.length} {t('列', meta.columns.length === 1 ? 'column' : 'columns')} · Parquet{' '}
        {size(meta.bytes)}
      </p>
      {resolution?.state === 'unavailable' && (
        <div className="warning">{systemText(resolution.reason)}</div>
      )}
      {resolution?.state === 'replay_required' && (
        <>
          <div className="warning">
            {english()
              ? `The cached table was cleared. Recalculate ${resolution.steps.join(' → ')} with the original script, without calling AI.`
              : `完整中间表已清除。使用原脚本复算 ${resolution.steps.join(' → ')}，不调用 AI。`}
          </div>
          <button
            className="primary mb-3"
            onClick={() =>
              task(t('正在复算', 'Recalculating'), async () => {
                await api('restoreOutput', args)
                refresh((i) => i + 1)
              })
            }
          >
            {t('确认复算', 'Recalculate')}
          </button>
        </>
      )}
    </>
  )
}

export function SaveDataset({ item, close, onReady }: any) {
  const { p, n, task, notify, reload } = useLab()
  const [format, change] = useState('parquet')
  const [ref, setRef] = useState<any>()
  return (
    <Modal
      title={
        onReady
          ? t('从中间结果继续', 'Continue from this result')
          : t('保存为项目数据', 'Save as project data')
      }
      close={close}
    >
      <p className="intro">
        {p.question_numbers[n.qid]} / {item.title} · {t(`第 ${n.serial} 次运行`, `Run ${n.serial}`)}
      </p>
      <OutputPicker item={item} run={n} onResolved={setRef} />
      {!onReady && (
        <>
          <select
            aria-label={t('保存格式', 'File format')}
            value={format}
            onChange={(e) => change(e.target.value)}
          >
            <option value="parquet">
              {t('Parquet · 保留类型', 'Parquet · Preserves data types')}
            </option>
            <option value="csv">CSV</option>
            <option value="xlsx">Excel</option>
          </select>
          <p className="muted my-3">
            {t(
              '在下一步选择目录或新建子文件夹。项目外的文件仅作导出。',
              'Choose a folder or create one in the next step. Files outside the project are exported only.',
            )}
          </p>
        </>
      )}
      <div className="end mt-4">
        <button className="outline" onClick={close}>
          {t('取消', 'Cancel')}
        </button>
        <button
          className="primary"
          disabled={!ref}
          onClick={() => {
            if (onReady) {
              close()
              onReady(ref)
              return
            }
            task(t('保存中间表', 'Saving table'), async () => {
              const result = await api('saveDataset', {
                ref,
                instance: p.instance,
                format,
                suggested_name: item.title,
              })
              if (result) {
                close()
                await reload()
                notify(
                  (result.inside
                    ? t('已添加到项目 · ', 'Added to project · ')
                    : t('已导出 · ', 'Exported · ')) + result.path,
                )
              }
            })
          }}
        >
          {onReady ? t('继续', 'Continue') : t('选择保存位置', 'Choose destination')}
        </button>
      </div>
    </Modal>
  )
}
