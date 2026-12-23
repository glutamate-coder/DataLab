import { useRef, useState } from 'react'
import { Plus, SquarePen, Trash2 } from 'lucide-react'
import { api, Field, Modal, useLab } from './common'
import { t } from './i18n'

type ProjectFact = {
  id: string
  question: string
  answer: string
  time: string
  updated?: string
}

type FactAction = { mode: 'add' } | { mode: 'edit' | 'delete'; original: ProjectFact }

function FactText({ fact }: { fact: ProjectFact }) {
  return (
    <div className="min-w-0 whitespace-pre-wrap [overflow-wrap:anywhere]">
      {fact.question && <strong className="block mb-1">{fact.question}</strong>}
      <p>{fact.answer}</p>
    </div>
  )
}

function FactDialog({ action, close }: { action: FactAction; close: (saved?: boolean) => void }) {
  const { p, setP, task, notify } = useLab()
  const original = action.mode === 'add' ? undefined : action.original
  const [title, setTitle] = useState(original?.question || '')
  const [body, setBody] = useState(original?.answer || '')
  const removing = action.mode === 'delete'
  const cancel = () => close()
  const heading = removing
    ? t('删除这条项目知识？', 'Delete this project note?')
    : original
      ? t('编辑项目知识', 'Edit project note')
      : t('新增项目知识', 'Add project note')
  const submit = () =>
    task(
      removing ? t('删除项目知识', 'Deleting note') : t('保存项目知识', 'Saving note'),
      async () => {
        const result = removing
          ? await api('deleteProjectFact', { instance: p.instance, original })
          : await api(original ? 'editProjectFact' : 'addProjectFact', {
              instance: p.instance,
              original,
              question: title,
              answer: body,
            })
        setP(result)
        close(true)
        notify(
          removing
            ? t('项目知识已删除', 'Project note deleted')
            : t('项目知识已保存', 'Project note saved'),
        )
      },
    )
  return (
    <Modal title={heading} close={cancel}>
      <form
        onKeyDown={(event) => {
          if (event.key === 'Escape' && !event.nativeEvent.isComposing) cancel()
        }}
        onSubmit={(event) => {
          event.preventDefault()
          submit()
        }}
      >
        {removing ? (
          <>
            <div className="max-h-48 overflow-auto">
              <FactText fact={action.original} />
            </div>
            <p className="muted my-4">
              {t(
                '删除后无法撤销。已有方案和报告仍保留当时的内容。',
                'This cannot be undone. Existing plans and reports will keep their original content.',
              )}
            </p>
          </>
        ) : (
          <>
            <Field label={t('标题（选填）', 'Title (optional)')}>
              <textarea
                autoFocus
                rows={
                  original && (original.question.length > 40 || original.question.includes('\n'))
                    ? 3
                    : 1
                }
                placeholder={t('例如，体重单位', 'For example, body mass units')}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
              />
            </Field>
            <Field label={t('知识内容', 'Note text')}>
              <textarea
                rows={5}
                required
                placeholder={t(
                  '例如，所有体重测量值均以克为单位。',
                  'All body mass measurements are in grams.',
                )}
                value={body}
                onChange={(event) => setBody(event.target.value)}
              />
            </Field>
          </>
        )}
        <div className="end">
          <button type="button" className="outline" autoFocus={removing} onClick={cancel}>
            {t('取消', 'Cancel')}
          </button>
          <button
            type="submit"
            className={removing ? 'primary trashConfirm' : 'primary'}
            disabled={!removing && !body.trim()}
          >
            {removing ? t('确认删除', 'Delete note') : t('保存知识', 'Save note')}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export function ProjectFacts() {
  const { p } = useLab()
  const [action, setAction] = useState<FactAction>()
  const [query, setQuery] = useState('')
  const list = useRef<HTMLUListElement>(null)
  const facts: ProjectFact[] = p.project_facts || []
  const term = query.trim().toLowerCase()
  const matches = facts
    .filter(
      (fact) =>
        fact.question.toLowerCase().includes(term) || fact.answer.toLowerCase().includes(term),
    )
    .reverse()
  return (
    <section className="projectFacts" aria-label={t('项目知识', 'Project notes')}>
      <div className="spread gap-3 flex-wrap">
        <h3>
          {t('项目知识', 'Project notes')}{' '}
          <small aria-live="polite">
            {term ? matches.length + ' / ' : ''}
            {facts.length}
          </small>
        </h3>
        <button
          className="outline"
          disabled={!!p.readonly}
          onClick={() => setAction({ mode: 'add' })}
        >
          <Plus />
          {t('新增知识', 'Add note')}
        </button>
      </div>
      <p className="muted mt-1">
        {t(
          '在这里记录各分支通用的定义和规则。后续分析时，这些内容可能发送给模型。',
          'Record definitions and rules for all branches. Future analyses may send these notes to the model.',
        )}
      </p>
      {facts.length > 0 && (
        <>
          <input
            className="mt-3"
            type="search"
            aria-label={t('搜索项目知识', 'Search project notes')}
            placeholder={t('搜索标题或内容', 'Search titles or text')}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value)
              list.current?.scrollTo(0, 0)
            }}
          />
          <ul className="max-h-80 overflow-y-auto" ref={list}>
            {matches.map((fact) => (
              <li key={fact.id}>
                <FactText fact={fact} />
                <div className="spread gap-3 flex-wrap mt-2">
                  <small>
                    {fact.updated ? t('更新于 ', 'Updated ') : t('添加于 ', 'Added ')}
                    {(fact.updated || fact.time)?.replace('T', ' ')}
                  </small>
                  <div className="row gap-4">
                    <button
                      className="link"
                      disabled={!!p.readonly}
                      onClick={() => setAction({ mode: 'edit', original: fact })}
                    >
                      <SquarePen />
                      {t('编辑', 'Edit')}
                    </button>
                    <button
                      className="link purgeText"
                      disabled={!!p.readonly}
                      onClick={() => setAction({ mode: 'delete', original: fact })}
                    >
                      <Trash2 />
                      {t('删除', 'Delete')}
                    </button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
          {!matches.length && (
            <p className="muted mt-3">{t('没有匹配的项目知识。', 'No matching notes.')}</p>
          )}
        </>
      )}
      {action && (
        <FactDialog
          action={action}
          close={(saved) => {
            if (saved && action.mode === 'add') {
              setQuery('')
              list.current?.scrollTo(0, 0)
            }
            if (saved && action.mode === 'delete' && facts.length === 1) setQuery('')
            setAction(undefined)
          }}
        />
      )}
    </section>
  )
}
