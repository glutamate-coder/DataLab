import { t, english, systemText } from './i18n'
import { useEffect, useReducer, useState } from 'react'
import { createPortal } from 'react-dom'
import { FilePenLine, AlertCircle, Trash2 } from 'lucide-react'
import { api, useLab, Modal } from './common'
import { PlanEditor } from './PlanEditor'

declare global {
  interface Window {
    dataLabClose?: (token: string) => boolean
  }
}

const key = (...parts) => JSON.stringify(parts)
const labels = () => ({
  question: t('新问题', 'New question'),
  background: t('项目背景', 'Project background'),
  explore: t('探索方向', 'Exploration topic'),
  chat: t('步骤追问', 'Follow-up'),
  clarification: t('待确认答案', 'Pending answer'),
  plan: t('方案修改', 'Plan edits'),
  redraw: t('绘图修改', 'Chart edits'),
})

// Keep only editor values. Pending flags, errors, model context and settings are never persisted.
class DraftFile {
  entries: Record<string, any> = {}
  enabled = true
  revision = ''
  blocked = ''
  error = ''
  dirty = false
  saving: Promise<void> | null = null
  timer?: number
  instance: string
  name: string
  readonly: string

  constructor(
    p,
    private refresh: () => void,
  ) {
    this.instance = p.instance
    this.name = p.name
    this.readonly = p.readonly
  }

  get count() {
    return Object.keys(this.entries).length
  }
  get local() {
    return this.enabled && !this.readonly && !this.blocked
  }
  get unprotected() {
    return this.dirty || !!this.error || (!this.local && this.count > 0)
  }
  edit(where, value) {
    if (value == null || value === '') {
      if (!(where in this.entries)) return
      delete this.entries[where]
    } else {
      this.entries[where] = value
    }
    this.refresh()
    if (this.local) {
      this.dirty = true
      // Keep saving during continuous typing. Remove submitted drafts promptly.
      if (this.timer == null || !value) {
        window.clearTimeout(this.timer)
        this.timer = window.setTimeout(() => void this.flush(), value ? 700 : 0)
      }
    }
  }

  async flush() {
    window.clearTimeout(this.timer)
    this.timer = undefined
    while (this.saving) await this.saving
    if (!this.dirty || this.readonly || this.blocked) return
    this.dirty = false
    this.error = ''
    const entries = {}
    if (this.enabled) {
      for (const [k, v] of Object.entries(this.entries)) {
        const [kind] = JSON.parse(k)
        if (kind === 'chat' || kind === 'explore') {
          if (v.text || v.quote) entries[k] = { text: v.text || '', quote: v.quote || null }
        } else if (kind === 'redraw') {
          const { text, source, index, base } = v
          entries[k] = { text, source, index, base }
        } else entries[k] = v
      }
    }
    this.saving = api('saveDrafts', {
      instance: this.instance,
      revision: this.revision,
      enabled: this.enabled,
      entries,
    })
      .then((revision) => {
        this.revision = revision
      })
      .catch((e) => {
        this.error = e.message || t('恢复副本写入失败。', 'Could not save the recovery copy.')
        this.dirty = true
      })
      .finally(() => {
        this.saving = null
        this.refresh()
      })
    this.refresh()
    await this.saving
    if (this.dirty && !this.error) await this.flush()
  }

  async configure(enabled: boolean) {
    this.enabled = enabled
    this.dirty = true
    await this.flush()
  }
}

class DraftFiles {
  byRoot = new Map<string, DraftFile>()
  constructor(private refresh: () => void) {}

  async load(p) {
    const prior = this.byRoot.get(p.root)
    const file = new DraftFile(p, this.refresh)
    try {
      const data = await api('readDrafts', { instance: p.instance })
      if (
        prior &&
        (prior.unprotected || prior.saving || Object.values(prior.entries).some((v) => v.pending))
      ) {
        prior.instance = p.instance
        prior.readonly = p.readonly
        if (prior.dirty) await prior.flush()
        return ''
      }
      file.entries = data.entries
      file.revision = data.revision
      file.enabled = data.enabled
      file.blocked = data.blocked || ''
    } catch {
      if (prior) file.entries = prior.entries
      file.blocked = t(
        '无法读取本机恢复副本，本次编辑仅在当前窗口保留。',
        'Could not read the local recovery copy. Edits will stay in this window only.',
      )
    }
    this.byRoot.set(p.root, file)
    return (
      systemText(file.blocked) ||
      (file.count && !prior
        ? t(
            '已找回 ' + file.count + ' 份本机草稿，点击底栏可继续编辑。',
            'Recovered ' +
              file.count +
              (file.count === 1 ? ' local draft.' : ' local drafts.') +
              ' Continue editing from the status bar.',
          )
        : '')
    )
  }

  async flush() {
    await Promise.all([...this.byRoot.values()].map((file) => file.flush()))
    return [...this.byRoot.values()].filter((file) => file.unprotected)
  }
}

export function useDrafts(project, node) {
  const [, refresh] = useReducer((x) => x + 1, 0)
  const [files] = useState(() => new DraftFiles(refresh))
  const file = files.byRoot.get(project?.root)
  const drafts = file?.entries || {}
  const step = project?.slice?.at
  const conversation =
    node && !node.incomplete
      ? key('chat', node.id, step?.run_id === node.id ? step.op_id : node.ops?.at(-1)?.id)
      : key('explore')
  const clarification = key('clarification', node?.id, node?.clarification?.token)
  const plan = key('plan', node?.id, String(node?.revision))
  const question = key('question')
  const background = key('background')
  const saved = project?.background.at(-1)?.text || ''
  const backgroundText = drafts[background]?.text ?? saved
  const previousText = drafts[background]?.previousText
  const write = (where, value) => file?.edit(where, value)
  // The draft file is shared by the steps of one project. Check it synchronously
  // so two sends in the same frame cannot both start a request. Late results
  // from a cancelled request must never change the replacement draft.
  const activeChat = () => Object.values<any>(drafts).find((entry) => entry?.pending?.id)?.pending
  const updateChat = (patch, requestId?: string) => {
    const current = drafts[conversation]
    if (current?.pending?.id !== requestId || (!requestId && patch.pending && activeChat()))
      return false
    const next = { ...current, ...patch }
    write(conversation, next.text || next.quote || next.pending || next.error ? next : null)
    return true
  }
  return {
    files,
    draftFile: file,
    ask: drafts[question] || '',
    setAsk: (s: string) => write(question, s),
    backgroundText,
    editBackground: (text: string) =>
      write(background, text === saved && previousText == null ? null : { text, previousText }),
    tidyBackground: (text: string) => {
      if (text !== backgroundText) write(background, { text, previousText: backgroundText })
    },
    undoTidy:
      previousText == null
        ? null
        : () => write(background, previousText === saved ? null : { text: previousText }),
    clearBackground: () => write(background, null),
    backgroundDirty: !!drafts[background],
    clarificationDraft: drafts[clarification] || {},
    saveClarification: (answer: string | null) =>
      write(clarification, answer ? { answer } : null),
    planDraft: drafts[plan],
    editPlanDraft: (value) => write(plan, value),
    chat: drafts[conversation] || {},
    activeChat: activeChat(),
    chatIsCurrent: (id: string) => drafts[conversation]?.pending?.id === id,
    updateChat,
    setQuote: (quote) => updateChat({ quote }),
  }
}

export function DraftStatus() {
  const { draftFile: file, setModal } = useLab()
  if (!file) return null
  const problem = file.error || file.blocked
  const label = problem
    ? t('草稿未同步', 'Drafts unsaved')
    : !file.local
      ? t('仅当前窗口', 'This window only')
      : file.dirty || file.saving
        ? t('草稿保存中…', 'Saving drafts…')
        : file.count
          ? t('本机草稿', 'Local drafts')
          : t('草稿自动保存在本机', 'Drafts autosave locally')
  return (
    <button
      className={problem ? 'text-amber-700' : 'accent'}
      title={t('管理未提交草稿与本机恢复设置', 'Manage drafts and local recovery')}
      onClick={() => setModal('drafts')}
    >
      {problem ? <AlertCircle /> : <FilePenLine />}
      {label}
      {file.count ? ' · ' + file.count + (english() ? '' : ' 份') : ''}
    </button>
  )
}

function DraftManager() {
  const {
    draftFile: file,
    p,
    setModal,
    focus,
    setView,
    overview,
    selectPath,
    revealAssistant,
    editChart,
  } = useLab()
  const [confirm, choose] = useState('')
  const close = () => setModal('')
  const resume = (kind, node, op, value) => {
    close()
    switch (kind) {
      case 'question':
        overview()
        break
      case 'background':
        setView('background')
        break
      case 'explore':
        overview()
        revealAssistant()
        break
      case 'chat':
        selectPath({ run_id: node.id, op_id: op })
        revealAssistant()
        break
      case 'redraw':
        focus(node)
        editChart({ source: value.source, index: value.index, base: value.base }, node.id)
        break
      case 'plan':
        focus(node)
        setModal('recoverPlan')
        break
      case 'clarification':
        focus(node)
        break
    }
  }
  const clear = async () => {
    if (confirm === 'broken') {
      file.blocked = ''
      await file.configure(true)
    } else if (confirm === 'disable') await file.configure(false)
    else file.edit(confirm, null)
    choose('')
  }
  if (confirm)
    return (
      <Modal
        title={
          confirm === 'disable'
            ? t('关闭此项目的草稿恢复？', 'Turn off draft recovery for this project?')
            : t('删除这份草稿？', 'Delete this draft?')
        }
        close={() => choose('')}
      >
        <p>
          {confirm === 'disable'
            ? t(
                '将移除此项目的本机恢复副本。未提交的输入在当前窗口仍可编辑，退出后无法找回。',
                'This removes the local recovery copy for this project. You can still edit unsent drafts in this window, but they will be lost when you exit.',
              )
            : confirm === 'broken'
              ? t(
                  '将移除无法读取的恢复副本，保留当前窗口的输入。',
                  'The unreadable recovery copy will be removed. Inputs in this window will stay intact.',
                )
              : t(
                  '未提交的内容将被移除。已保存的分析和项目记录会保留。',
                  'The draft will be removed. Saved analyses and project records will stay intact.',
                )}
        </p>
        <div className="end mt-4">
          <button className="outline" autoFocus onClick={() => choose('')}>
            {t('取消', 'Cancel')}
          </button>
          <button className="soft purgeText" onClick={clear}>
            {confirm === 'disable'
              ? t('关闭恢复', 'Turn off recovery')
              : t('确认删除', 'Delete draft')}
          </button>
        </div>
      </Modal>
    )
  return (
    <Modal title={t('未提交的草稿', 'Unsubmitted drafts')} close={close}>
      <label className="checkline mb-3">
        <input
          type="checkbox"
          checked={!!file.local}
          disabled={!!file.readonly || !!file.blocked || !!file.saving}
          onChange={(e) => (e.target.checked ? file.configure(true) : choose('disable'))}
        />
        {t('在此项目保留本机草稿', 'Keep local drafts for this project')}
      </label>
      <p className="muted">
        {t(
          '草稿由当前 Windows 账户加密，仅用于恢复编辑，不会自动提交。',
          'Windows encrypts drafts for this account. They are used only for recovery and never submitted automatically.',
        )}
      </p>
      {(file.readonly || file.blocked || file.error) && (
        <div className="warning mt-3">
          {systemText(file.readonly || file.blocked || file.error)}
          {file.blocked && file.revision && !file.readonly && (
            <button className="link ml-2" onClick={() => choose('broken')}>
              {t('清除失效副本', 'Clear invalid copy')}
            </button>
          )}
          {file.error && !file.readonly && (
            <button className="link ml-2" onClick={() => file.flush()}>
              {t('重试保存', 'Retry save')}
            </button>
          )}
        </div>
      )}
      {!file.count && (
        <p className="muted mt-4">
          {t('当前项目没有未提交的草稿。', 'This project has no unsubmitted drafts.')}
        </p>
      )}
      {Object.entries<any>(file.entries).map(([where, value]) => {
        const [kind, id, op] = JSON.parse(where)
        const node = p.nodes.find((n) => n.id === id)
        const source =
          kind === 'redraw' &&
          (p.nodes.find((n) => n.id === value.source) || p.sources?.[value.source])
        const stale =
          id &&
          (!node ||
            (kind === 'clarification' && node.clarification?.token !== op) ||
            (kind === 'plan' && String(node.revision) !== op) ||
            (kind === 'redraw' &&
              (!source?.result?.charts?.[value.index] ||
                value.base >
                  (node.variants || []).filter(
                    (v) => v.source_run === value.source && v.index === value.index && v.chart,
                  ).length)) ||
            (kind === 'chat' && op && !node.ops?.some((o) => o.id === op)))
        const preview =
          typeof value === 'string'
            ? value
            : value.answer || value.text || value.request || value.quote?.text || value.plan?.name
        return (
          <div key={where} className="border-t mt-4 pt-3">
            <div className="row gap-2">
              <strong className="truncate">
                {node ? p.question_numbers[node.qid] + ' · ' : ''}
                {labels()[kind]}
              </strong>
              {!stale && (
                <button
                  className="link ml-auto"
                  disabled={value.pending}
                  onClick={() => resume(kind, node, op, value)}
                >
                  {t('继续编辑', 'Continue editing')}
                </button>
              )}
              <button
                title={t('删除草稿', 'Delete draft')}
                disabled={value.pending}
                className={'mini ' + (stale ? 'ml-auto' : '')}
                onClick={() => choose(where)}
              >
                <Trash2 />
              </button>
            </div>
            {stale ? (
              <details className="mt-2">
                <summary>
                  {t(
                    '原步骤已更改或移除，可查看和复制原稿',
                    'The original step changed or was removed. View or copy the draft.',
                  )}
                </summary>
                <textarea
                  className="w-full"
                  readOnly
                  rows={5}
                  value={
                    value.plan
                      ? [value.request, JSON.stringify(value.plan, null, 2)]
                          .filter(Boolean)
                          .join('\n')
                      : preview
                  }
                />
              </details>
            ) : (
              <p className="muted truncate">{preview}</p>
            )}
          </div>
        )
      })}
    </Modal>
  )
}

export function DraftDialogs() {
  const { files, modal, setModal, n, planDraft } = useLab()
  const [pending, setPending] = useState<any>(null)
  const [closing, setClosing] = useState(false)
  const cancel = () => setPending(null)
  const requestClose = async (token, retry = false) => {
    setClosing(true)
    try {
      if (retry) {
        for (const file of pending.files)
          if (!file.enabled && !file.readonly && !file.blocked) await file.configure(true)
      }
      const unsafe = await files.flush()
      if (unsafe.length) setPending({ token, files: unsafe })
      else {
        cancel()
        await api('finishClose', { token })
      }
    } finally {
      setClosing(false)
    }
  }
  useEffect(() => {
    window.dataLabClose = (token) => {
      void requestClose(token)
      return true
    }
    return () => {
      delete window.dataLabClose
    }
  }, [files])
  useEffect(() => {
    if (!pending) return
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopImmediatePropagation()
        cancel()
      }
    }
    window.addEventListener('keydown', escape, true)
    return () => window.removeEventListener('keydown', escape, true)
  }, [pending])
  return (
    <>
      {modal === 'drafts' && <DraftManager />}
      {modal === 'recoverPlan' && n && (
        <PlanEditor initial={planDraft?.initial || {}} close={() => setModal('')} />
      )}
      {pending &&
        createPortal(
          <div className="error draftExit">
            <Modal title={t('还有未保存的输入', 'Unsaved drafts')} close={cancel}>
              <p>
                {t(
                  '以下项目仍有草稿仅在当前窗口保留。退出后，这些更改会丢失。',
                  'Some drafts in these projects exist only in this window. Exiting will discard those changes.',
                )}
              </p>
              {pending.files.map((file) => (
                <p key={file.instance} className="mt-2 break-all">
                  {file.name}　
                  {systemText(file.error || file.blocked || file.readonly) ||
                    t('本机恢复已关闭', 'Local recovery is off')}
                </p>
              ))}
              <div className="end mt-4 flex-wrap">
                <button className="outline" autoFocus disabled={closing} onClick={cancel}>
                  {t('返回编辑', 'Return to editing')}
                </button>
                <button
                  className="soft purgeText"
                  disabled={closing}
                  onClick={() => {
                    cancel()
                    api('finishClose', { token: pending.token })
                  }}
                >
                  {t('放弃未保存内容并退出', 'Discard unsaved changes and exit')}
                </button>
                {pending.files.every((file) => !file.readonly && !file.blocked) && (
                  <button
                    className="primary"
                    disabled={closing}
                    onClick={() => requestClose(pending.token, true)}
                  >
                    {pending.files.some((file) => !file.enabled)
                      ? t('开启恢复并保留后退出', 'Enable recovery, save and exit')
                      : t('重试保存并退出', 'Retry save and exit')}
                  </button>
                )}
              </div>
            </Modal>
          </div>,
          document.body,
        )}
    </>
  )
}
