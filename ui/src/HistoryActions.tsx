import { t, english, systemText } from './i18n'
import { useLayoutEffect, useRef, useState, type MouseEvent } from 'react'
import { createPortal } from 'react-dom'
import { GitBranch, GitFork, RotateCcw, Star, Trash2, PencilLine } from 'lucide-react'
import { api, Field, Modal, size, statuses, useLab } from './common'
import { OutputPicker } from './SaveDataset'
import type { Selection } from './paths'

type Scope = 'run' | 'branch' | 'question'
type Target = {
  qid: string
  title: string
  fullTitle?: string
  run?: string
  branch?: string
  at?: Selection
  version?: string
  count?: number
}
type Menu = Target & { x: number; y: number; origin: HTMLElement }
type Preview = {
  scope: Scope
  qid: string
  key: string
  title: string
  question: string
  token: string
  blocked: string
  shared: string[]
  runs: {
    id: string
    name: string
    created?: string
    serial?: number
    branch?: number
    favorite: boolean
    status: string
  }[]
}

function HistoryMenu({
  menu,
  close,
  choose,
}: {
  menu: Menu
  close: () => void
  choose: (s: Scope | 'fork' | 'rename') => void
}) {
  const { p } = useLab()
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const box = ref.current!
    box.style.left = Math.max(8, Math.min(menu.x, window.innerWidth - box.offsetWidth - 8)) + 'px'
    const bottom = window.innerHeight - box.offsetHeight - 8
    const top = menu.y <= bottom ? menu.y : menu.y - box.offsetHeight
    box.style.top = Math.max(8, Math.min(top, bottom)) + 'px'
    box.querySelector('button')?.focus({ preventScroll: true })
    const outside = (e: Event) => {
      if (!box.contains(e.target as Node)) close()
    }
    window.addEventListener('pointerdown', outside, true)
    // At the bottom of the tree even a one-pixel change in row height can
    // dispatch a scroll event. Dismiss on user input, not layout changes.
    window.addEventListener('wheel', outside, { capture: true, passive: true })
    window.addEventListener('blur', close)
    window.addEventListener('resize', close)
    return () => {
      window.removeEventListener('pointerdown', outside, true)
      window.removeEventListener('wheel', outside, true)
      window.removeEventListener('blur', close)
      window.removeEventListener('resize', close)
    }
  }, [menu])

  return (
    <div
      role="menu"
      aria-label={t('分析历史操作', 'History actions')}
      className="historyMenu"
      ref={ref}
      onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          menu.origin.focus({ preventScroll: true })
          close()
        } else if (e.key === 'Tab') close()
        else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
          e.preventDefault()
          const buttons = Array.from(e.currentTarget.querySelectorAll('button'))
          const index = buttons.indexOf(document.activeElement as HTMLButtonElement)
          buttons[
            (index + (e.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length
          ].focus()
        }
      }}
    >
      <div className="truncate" title={menu.title}>
        {p.question_numbers[menu.qid]} · {menu.title}
      </div>
      {menu.at && (
        <button role="menuitem" className="newBranch" onClick={() => choose('fork')}>
          <GitFork size={15} />
          {t('从此分支新建分析', 'Analyze from here')}
        </button>
      )}
      {(menu.at?.op_id || !menu.run) && (
        <button role="menuitem" onClick={() => choose('rename')}>
          <PencilLine size={15} /> {t('修改显示名称', 'Rename')}
        </button>
      )}
      {menu.run ? (
        <button
          role="menuitem"
          aria-label={
            menu.branch
              ? t('删除这次分析', 'Delete this run')
              : t('删除这份方案', 'Delete this plan')
          }
          onClick={() => choose('run')}
        >
          <Trash2 size={15} />
          <span>
            {menu.branch
              ? t('删除这次分析', 'Delete this run')
              : t('删除这份方案', 'Delete this plan')}
            {menu.version && <small className="block truncate">{menu.version}</small>}
          </span>
        </button>
      ) : (
        <button role="menuitem" onClick={() => choose('question')}>
          <Trash2 size={15} />
          {t('删除整个问题', 'Delete question')}
        </button>
      )}
      {menu.branch && (
        <button
          role="menuitem"
          aria-label={t('删除此分支', 'Delete branch')}
          onClick={() => choose('branch')}
        >
          <GitBranch size={15} />
          {t('删除此分支', 'Delete branch')}{' '}
          <small className="ml-auto">
            {menu.count} {t('次运行', menu.count === 1 ? 'run' : 'runs')}
          </small>
        </button>
      )}
    </div>
  )
}

function BranchDialog({ target, close }: { target: Target; close: () => void }) {
  const { p, draft } = useLab()
  const [request, setRequest] = useState('')
  const [ref, setRef] = useState<any>()
  const [original, setOriginal] = useState(false)
  const at = target.at!
  const run = p.nodes.find((node) => node.id === at.run_id)
  const ops = run.ops || []
  const end = ops.findIndex((o) => o.id === at.op_id)
  const source = ops
    .slice(0, end + 1)
    .reverse()
    .find((o) => Object.keys(run.evidence?.[o.id]?.ports || {}).length)
  const reuse = !!source && !original
  const submit = () => {
    close()
    draft({
      question: run.question,
      parent: run.id,
      origin_at: at,
      request: request.trim(),
      reuse,
      ref: reuse ? ref : undefined,
      from_root: !reuse,
    })
  }
  useLayoutEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [])
  return (
    <Modal title={t('从此分支新建分析', 'New analysis from this branch')} close={close}>
      <h3>
        {p.question_numbers[target.qid]} · {target.title}
      </h3>
      <p className="muted mt-1 mb-4">
        {run.plan.name} · {t(`第 ${run.serial} 次运行`, `Run ${run.serial}`)}
      </p>
      {source ? (
        <label className="checkline">
          <input
            type="checkbox"
            checked={reuse}
            onChange={(e) => {
              setOriginal(!e.target.checked)
              setRef(null)
            }}
          />
          {source.id === at.op_id
            ? t('沿用本步输出', 'Use the output of ')
            : t(
                '本步没有完整表，沿用最近的输出',
                'No complete table here. Use the latest output from ',
              )}
          {t('「', '“')}
          {source.title}
          {t('」', '”')}
        </label>
      ) : (
        at.op_id && (
          <p className="muted">
            {t('截至这一步没有可沿用的完整表。', 'No complete table is available up to this step.')}
          </p>
        )
      )}
      {reuse ? (
        <OutputPicker
          item={{ ...source, output: run.evidence[source.id] }}
          run={run}
          onResolved={setRef}
        />
      ) : (
        <p className="my-3">
          {t('从该版本的原始数据开始计算', 'Start from the original inputs for this run')} ·{' '}
          {run.inputs.map((f) => f.path).join(t('、', ', '))}
        </p>
      )}
      <Field
        label={t('接下来想分析什么？', 'What would you like to analyze next?')}
        hint={t(
          '生成一份新草稿，保留原分支和运行结果。',
          'Create a new draft and keep the original branch and results.',
        )}
      >
        <textarea rows={4} autoFocus value={request} onChange={(e) => setRequest(e.target.value)} />
      </Field>
      <div className="end">
        <button className="outline" onClick={close}>
          {t('取消', 'Cancel')}
        </button>
        <button className="primary" disabled={!request.trim() || (reuse && !ref)} onClick={submit}>
          {t('生成新方案', 'Create plan')}
        </button>
      </div>
    </Modal>
  )
}

function NameDialog({ target, close }: { target: Target; close: () => void }) {
  const { p, task, applyHistory, notify } = useLab()
  const key = target.at?.op_id || target.qid
  const old = p.paths.labels?.[key] || ''
  const [text, setText] = useState(target.title)
  const value = text.trim()
  const limit =
    /[A-Za-z]/.test(value) && !/[\u2e80-\u9fff\uf900-\ufaff]/u.test(value)
      ? 22
      : !value && english()
        ? 22
        : 12
  const valid = !!value && Array.from(value).length <= limit && /[\p{L}\p{N}]/u.test(value)
  useLayoutEffect(() => {
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [])
  const save = (name: string) =>
    task(t('更新显示名称', 'Updating name'), async () => {
      const state = await api('renameHistory', {
        instance: p.instance,
        key,
        value: name,
        expected: old,
      })
      applyHistory(state)
      close()
      notify(
        name ? t('显示名称已更新', 'Name updated') : t('已恢复默认名称', 'Default name restored'),
      )
    })
  return (
    <Modal title={t('修改显示名称', 'Rename')} close={close}>
      <p className="muted mb-4">
        {t(
          '仅更改这个项目中的显示名称。共用此步骤的分支同步显示，计算和结果保持不变。',
          'This changes the name in this project and all branches that share the step. Calculations and results stay the same.',
        )}
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (valid) save(value)
        }}
      >
        <Field
          label={
            target.at ? t('步骤简称', 'Short step name') : t('问题简称', 'Short question name')
          }
          hint={
            t(
              limit === 12 ? '建议 4 至 8 个字，已输入 ' : '建议使用简短词组，已输入 ',
              'Keep it short · ',
            ) +
            Array.from(value).length +
            ' / ' +
            limit
          }
        >
          <input
            autoFocus
            value={text}
            onFocus={(e) => e.target.select()}
            onChange={(e) => setText(e.target.value)}
          />
        </Field>
        {target.fullTitle && target.fullTitle !== target.title && (
          <p className="muted mb-4 line-clamp-3 break-words" title={target.fullTitle}>
            {target.fullTitle}
          </p>
        )}
        <div className="end">
          {old && (
            <button type="button" className="link mr-auto" onClick={() => save('')}>
              {t('恢复默认', 'Restore default')}
            </button>
          )}
          <button type="button" className="outline" onClick={close}>
            {t('取消', 'Cancel')}
          </button>
          <button type="submit" className="primary" disabled={!valid}>
            {t('保存名称', 'Save name')}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function deleteWarning(message: string) {
  if (!english()) return message
  switch (message) {
    case '其中有任务还在进行，请等待完成或取消任务后再删除。':
      return 'Some tasks are still running. Wait for them to finish or cancel them before deleting.'
    case '有新方案正在读取这次分析，请等待方案生成或取消任务后再删除。':
      return 'A new plan is using this run. Wait for it to finish or cancel it before deleting.'
    default:
      return systemText(message)
  }
}

export function useHistoryActions() {
  const { p, task, applyHistory, notify } = useLab()
  const [menu, setMenu] = useState<Menu>()
  const [rename, setRename] = useState<Target>()
  const [branch, setBranch] = useState<Target>()
  const [preview, setPreview] = useState<Preview>()
  useLayoutEffect(() => {
    if (!preview) return
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setPreview(undefined)
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [preview])

  function openMenu(e: MouseEvent<HTMLElement>, target: Target) {
    e.preventDefault()
    e.stopPropagation()
    if (p.readonly) return notify(systemText(p.readonly))
    const origin =
      e.currentTarget.closest('.pathRow')?.querySelector<HTMLButtonElement>('.treeTarget') ||
      e.currentTarget
    const box = origin.getBoundingClientRect()
    setMenu({
      ...target,
      origin,
      x: e.clientX || box.left + 20,
      y: e.clientY || box.bottom,
    })
  }
  function choose(scope: Scope | 'fork' | 'rename') {
    if (!menu) return
    setMenu(undefined)
    if (scope === 'fork') return setBranch(menu)
    if (scope === 'rename') return setRename(menu)
    const key = scope === 'question' ? menu.qid : scope === 'branch' ? menu.branch : menu.run
    task(t('检查删除范围', 'Checking affected records'), async () => {
      setPreview(
        await api('previewDelete', {
          instance: p.instance,
          scope,
          qid: menu.qid,
          key,
        }),
      )
    })
  }
  function confirm() {
    if (!preview || preview.blocked) return
    const { scope, qid, key, token } = preview
    setPreview(undefined)
    task(t('移入项目回收站', 'Moving to project trash'), async () => {
      const state = await api('deleteHistory', {
        instance: p.instance,
        scope,
        qid,
        key,
        token,
      })
      applyHistory(state)
      notify(
        t(
          '已移入项目回收站，可在「分析历史」旁恢复',
          'Moved to project trash. Restore it from the trash icon next to History.',
        ),
      )
    })
  }

  const dialogs = createPortal(
    <>
      {menu && <HistoryMenu menu={menu} choose={choose} close={() => setMenu(undefined)} />}
      {rename && <NameDialog target={rename} close={() => setRename(undefined)} />}
      {branch && <BranchDialog target={branch} close={() => setBranch(undefined)} />}
      {preview && (
        <Modal
          title={
            preview.scope === 'question'
              ? t('删除整个问题', 'Delete question')
              : preview.scope === 'branch'
                ? t('删除此分支', 'Delete branch')
                : t('删除单条记录', 'Delete one record')
          }
          close={() => setPreview(undefined)}
        >
          <h3>
            {p.question_numbers[preview.qid]} · {preview.question}
          </h3>
          <p className="mt-2">
            {preview.scope === 'question'
              ? t(
                  '将删除这个问题下的全部方案和运行记录',
                  'All plans and runs for this question will be deleted',
                )
              : preview.scope === 'branch'
                ? t(
                    `将删除经过「${preview.title}」的所有运行版本及后续分支`,
                    `All runs passing through “${preview.title}” and their subsequent branches will be deleted`,
                  )
                : t(
                    '仅删除下方这条记录，保留其他版本和后续分支',
                    'Only the record below will be deleted. Other versions and subsequent branches will be kept',
                  )}
            {preview.scope !== 'run' &&
              t(
                `，共 ${preview.runs.length} 条`,
                ` (${preview.runs.length} ${preview.runs.length === 1 ? 'record' : 'records'})`,
              )}
            {t('。', '.')}
          </p>
          <div className="historyList">
            {preview.runs.map((r) => (
              <div className="historyEntry" key={r.id}>
                <div>
                  <b>{r.name}</b>{' '}
                  {r.favorite && (
                    <Star
                      className="inline"
                      aria-label={t('主要结果', 'Starred result')}
                      size={14}
                      color="#bc8015"
                      fill="#efc764"
                    />
                  )}
                  <small className="block">
                    {r.branch &&
                      t(
                        `方案 ${r.branch} · 第 ${r.serial} 次运行 · `,
                        `Plan ${r.branch} · Run ${r.serial} · `,
                      )}
                    {r.created?.replace('T', ' ')}
                  </small>
                </div>
                <span className="shrink-0">{statuses[r.status]}</span>
              </div>
            ))}
          </div>
          {preview.blocked ? (
            <div className="warning">{deleteWarning(preview.blocked)}</div>
          ) : (
            <>
              {!!preview.shared.length && (
                <p className="mb-2 accent break-words">
                  {t(
                    `其他路径仍会保留「${preview.shared.join(' → ')}」。`,
                    `Other paths will keep “${preview.shared.join(' → ')}”.`,
                  )}
                </p>
              )}
              <p className="muted">
                {t(
                  '可从项目回收站恢复。原始数据、另存的数据和本地结果文件都会保留。',
                  'You can restore these records from project trash. Original data, saved datasets and local results will be kept.',
                )}
              </p>
            </>
          )}
          <div className="end mt-5">
            <button className="outline" autoFocus onClick={() => setPreview(undefined)}>
              {t('取消', 'Cancel')}
            </button>
            <button className="primary trashConfirm" disabled={!!preview.blocked} onClick={confirm}>
              <Trash2 size={16} />
              {t('移入回收站', 'Move to trash')}
            </button>
          </div>
        </Modal>
      )}
    </>,
    document.body,
  )
  return { openMenu, dialogs }
}

type PurgePreview = {
  id: string
  title: string
  token: string
  count: number
  batches: number
  files: string[]
  kept: string[]
  bytes: number
}

function PurgeFiles({ title, files }: { title: string; files: string[] }) {
  if (!files.length) return null
  return (
    <details className="purgeFiles">
      <summary>
        {title} · {files.length} {t('个文件', files.length === 1 ? 'file' : 'files')}
      </summary>
      <ul>
        {files.map((path) => (
          <li key={path}>{path}</li>
        ))}
      </ul>
    </details>
  )
}

function TrashDialog() {
  const { p, task, setModal, applyHistory, notify } = useLab()
  const [preview, setPreview] = useState<PurgePreview>()
  const close = () => setModal('')
  const check = (id: string) =>
    task(t('核对文件和其他路径的引用', 'Checking files and shared references'), async () => {
      setPreview(await api('previewPurge', { instance: p.instance, id }))
    })
  const clean = () =>
    task(t('清理本地文件', 'Removing unused files'), async () => {
      const state = preview
        ? await api('purgeHistory', {
            instance: p.instance,
            id: preview.id,
            token: preview.token,
          })
        : await api('retryCleanup', { instance: p.instance })
      applyHistory(state)
      setPreview(undefined)
      if (state.pending_cleanup) return
      close()
      notify(
        preview
          ? t(
              `已彻底删除 ${preview.count} 条记录并清理独占文件`,
              `Permanently deleted ${preview.count} ${preview.count === 1 ? 'record' : 'records'} and removed unshared files`,
            )
          : t('待清理文件已处理', 'Pending cleanup complete'),
      )
    })
  if (preview)
    return (
      <Modal
        title={
          preview.id === 'all'
            ? t('清空项目回收站', 'Empty project trash')
            : t('彻底删除记录', 'Delete permanently')
        }
        close={close}
      >
        <h3 className="break-words">
          {preview.id === 'all' ? t('全部回收站记录', 'All records in trash') : preview.title}
        </h3>
        <p className="mt-2">
          {t(
            `将永久删除 ${preview.count} 条分析记录，`,
            `Permanently deleting ${preview.count} ${preview.count === 1 ? 'record' : 'records'} `,
          )}
          <strong className="purgeText">{t('无法恢复', 'cannot be undone')}</strong>
          {t('。', '.')}
        </p>
        <div className="purgeSpace">
          <span>{t('预计释放空间', 'Estimated space freed')}</span>
          <b>{size(preview.bytes)}</b>
        </div>
        <p className="mb-3">
          {preview.files.length
            ? t(
                '将清理这些记录独占的脚本、结果和中间表缓存。',
                'Scripts, results and cached tables used only by these records will be deleted. ',
              )
            : t('没有需要清理的独占文件。', 'No files are exclusive to these records. ')}
          {t(
            '原始数据、另存的数据，以及其他路径和回收站记录仍在使用的文件会保留。',
            'Original data, saved datasets and files used by other paths or records in the trash will be kept.',
          )}
        </p>
        <PurgeFiles title={t('将删除', 'To be deleted')} files={preview.files} />
        <PurgeFiles title={t('仍在使用，保留', 'In use and kept')} files={preview.kept} />
        <div className="end mt-5">
          <button autoFocus className="outline" onClick={() => setPreview(undefined)}>
            {t('取消', 'Cancel')}
          </button>
          <button className="primary trashConfirm" onClick={clean}>
            <Trash2 size={15} />
            {t('确认彻底删除', 'Delete permanently')}
          </button>
        </div>
      </Modal>
    )
  return (
    <Modal title={t('项目回收站', 'Project trash')} close={close}>
      {!!p.pending_cleanup && (
        <div className="warning">
          {t(
            `记录已彻底删除。还有 ${p.pending_cleanup} 个文件未能清理，请关闭占用文件的程序后重试。`,
            `Records were deleted. Close any programs using the remaining ${p.pending_cleanup} ${p.pending_cleanup === 1 ? 'file' : 'files'} and try again.`,
          )}
          <button className="link ml-2" disabled={!!p.readonly} onClick={clean}>
            {t('重试清理', 'Retry cleanup')}
          </button>
        </div>
      )}
      {!!p.trash.length && (
        <p className="muted">
          {t(
            '每次删除的记录可一起恢复到原来的分析路径。',
            'Records deleted together can be restored to their original paths as a group.',
          )}
        </p>
      )}
      {p.trash.map((batch) => (
        <div className="historyEntry" key={batch.id}>
          <div>
            <b title={t('固定 ID ', 'Permanent ID ') + batch.qid}>
              {p.question_numbers[batch.qid] || t('已删除问题', 'Deleted question')} · {batch.title}
            </b>
            <small className="block">
              {
                {
                  run: t('单条记录', 'One record'),
                  branch: t('分支', 'Branch'),
                  question: t('整个问题', 'Question'),
                }[batch.scope]
              }{' '}
              · {batch.count} {t('条', batch.count === 1 ? 'record' : 'records')} ·{' '}
              {batch.time.replace('T', ' ')}
            </small>
          </div>
          <div className="row shrink-0 gap-1">
            <button
              className="outline"
              disabled={!!p.readonly}
              onClick={() =>
                task(t('恢复分析历史', 'Restoring history'), async () => {
                  const state = await api('restoreHistory', {
                    instance: p.instance,
                    id: batch.id,
                  })
                  applyHistory(state)
                  close()
                  notify(
                    t(
                      `已恢复 ${batch.count} 条分析记录`,
                      `Restored ${batch.count} ${batch.count === 1 ? 'record' : 'records'}`,
                    ),
                  )
                })
              }
            >
              <RotateCcw size={15} />
              {t('恢复', 'Restore')}
            </button>
            <button
              className="soft purgeText"
              disabled={!!p.readonly}
              onClick={() => check(batch.id)}
            >
              {t('彻底删除', 'Delete permanently')}
            </button>
          </div>
        </div>
      ))}
      {p.trash.length > 1 && (
        <div className="end pt-3 border-t">
          <button className="soft purgeText" disabled={!!p.readonly} onClick={() => check('all')}>
            <Trash2 size={15} />
            {t('清空回收站', 'Empty trash')}
          </button>
        </div>
      )}
    </Modal>
  )
}

export function RecycleBin() {
  const { p, modal, setModal } = useLab()
  if (!p.trash?.length && !p.pending_cleanup) return null
  return (
    <>
      <button
        title={t('项目回收站', 'Project trash')}
        aria-label={t('项目回收站', 'Project trash')}
        className="mini"
        onClick={() => setModal('trash')}
      >
        <Trash2 />
      </button>
      {modal === 'trash' && createPortal(<TrashDialog />, document.body)}
    </>
  )
}
