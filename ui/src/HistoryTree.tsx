import { t, english, systemText } from './i18n'
import { useMemo, useState, useRef, useEffect } from 'react'
import {
  ChevronRight,
  ChevronDown,
  Star,
  GitBranch,
  Search,
  X,
  ListCollapse,
  ListTree,
  MoreHorizontal,
} from 'lucide-react'
import { api, useLab, statuses, label } from './common'
import { TreeItem, same } from './paths'
import { useHistoryActions } from './HistoryActions'

function normalize(text?: string) {
  return typeof text === 'string'
    ? text.normalize('NFKC').toLocaleLowerCase().replace(/\s+/g, '')
    : ''
}

export function HistoryTree() {
  const { p, n, focus, selectPath, setP, setError, compare, setCompare } = useLab()
  const { openMenu, dialogs } = useHistoryActions()
  const [query, setQuery] = useState('')
  const term = normalize(query)
  const index = useMemo(() => new Map<string, any>(p.nodes.map((x) => [x.id, x])), [p.nodes])
  const pane = useRef<HTMLDivElement>(null)
  const [single, showBranch] = useState(false)
  const canFocus = !!n?.folder && p.nodes.length > 1
  const solo = canFocus && single && !term
  const [searchFolded, setSearchFolded] = useState(new Set<string>())
  const folded = new Set(p.paths.folded)
  const hiddenAt = (key: string) => (term || solo ? searchFolded.has(key) : folded.has(key))
  const allFolded = p.tree.every((q) => folded.has(q.id))
  const cursor = useRef(-1)
  const clearQuery = (text: string) => {
    cursor.current = -1
    setSearchFolded(new Set())
    setQuery(text)
  }
  useEffect(() => {
    if (!canFocus) showBranch(false)
    pane.current?.querySelector('.selected')?.scrollIntoView({ block: 'nearest' })
  }, [n?.id, p.slice?.at?.op_id, canFocus, solo, !!term])
  const { shown, hits, targets, preferred } = useMemo(() => {
    const shown = new Set<string>()
    const hits = new Set<string>()
    const preferred = new Map<string, string>()
    const targets: Array<{ run_id: string; op_id?: string }> = []
    const has = (...parts: (string | undefined)[]) => parts.some((x) => normalize(x).includes(term))
    if (term) {
      for (const question of p.tree) {
        const all = has(question.title, question.full_title, p.question_numbers[question.id])
        const initial = targets.length
        const visit = (item: TreeItem, inherited: boolean) => {
          const direct = has(item.title, item.full_title)
          const byInput =
            !item.op_id && index.get(item.runs[0]).inputs.some((x) => has(x.path, x.key))
          const matchingVersion =
            !direct && item.op_id
              ? item.runs.find((id) => {
                  const node = index.get(id)
                  return (
                    node.ops?.at(-1)?.id === item.op_id && has(node.plan.full_name, node.plan.name)
                  )
                })
              : undefined
          if (matchingVersion) preferred.set(item.id, matchingVersion)
          const matched = direct || byInput || !!matchingVersion
          if (matched) {
            hits.add(item.id)
            const run_id =
              matchingVersion ||
              item.runs.filter((id) => index.get(id).status === 'done').at(-1) ||
              item.runs.at(-1)!
            targets.push({ run_id, op_id: item.op_id })
          }
          for (const child of item.children) visit(child, inherited || byInput)
          if (inherited || matched || item.children.some((ch) => shown.has(ch.id)))
            shown.add(item.id)
        }
        for (const item of question.roots) visit(item, all)
        for (const id of question.drafts) {
          const plan = index.get(id).plan
          const matched =
            has(plan.name, plan.full_name) || plan.steps?.some((s) => has(s.title, s.short_title))
          if (all || matched) shown.add(id)
          if (matched) targets.push({ run_id: id })
        }
        if (all && targets.length === initial) {
          const versions = question.roots.flatMap((r) => r.runs)
          const run_id =
            versions.filter((id) => index.get(id).status === 'done').at(-1) ||
            question.drafts.at(-1) ||
            versions.at(-1)
          if (run_id) targets.push({ run_id })
        }
        if (all || targets.length > initial) shown.add(question.id)
      }
    }
    return { shown, hits, targets, preferred }
  }, [term, p.tree, index, p.question_numbers])
  const jump = (backward: boolean) => {
    if (!targets.length) return
    const position = cursor.current
    cursor.current =
      position < 0 && backward
        ? targets.length - 1
        : (position + (backward ? -1 : 1) + targets.length) % targets.length
    const at = targets[cursor.current]
    setSearchFolded(new Set())
    if (at.op_id === undefined) focus(index.get(at.run_id))
    else selectPath(at)
  }
  const bulk = () =>
    api('foldQuestions', { instance: p.instance, collapsed: !allFolded })
      .then((state) =>
        setP((prev) =>
          prev?.instance === state.instance ? { ...prev, paths: state.paths } : prev,
        ),
      )
      .catch((e) => setError(systemText(e.message)))
  function toggle(id: string) {
    if (term || solo) {
      const hidden = new Set(searchFolded)
      if (hidden.has(id)) hidden.delete(id)
      else hidden.add(id)
      setSearchFolded(hidden)
      return
    }
    api('setFold', {
      instance: p.instance,
      group_id: id,
      collapsed: !folded.has(id),
    })
      .then((x) =>
        setP((prev) => (prev?.instance === x.instance ? { ...prev, paths: x.paths } : prev)),
      )
      .catch((e) => setError(systemText(e.message)))
  }
  function branch(item: TreeItem) {
    if ((term && !shown.has(item.id)) || (solo && !item.runs.includes(n.id))) return null
    const versions = item.runs.map((id) => index.get(id))
    const run =
      index.get(preferred.get(item.id) || '') ||
      versions.find((x) => x.id === n?.id) ||
      versions.filter((x) => x.status === 'done').at(-1) ||
      versions.at(-1)
    const at = { run_id: run.id, op_id: item.op_id }
    const active = same(p.slice?.at, at) && n?.id === run.id
    const hidden = hiddenAt(item.id)
    const files = run.inputs.map((x) => x.path.split('/').pop())
    const title = item.op_id
      ? item.title
      : files.length > 1
        ? files.length + t(' 份输入', ' inputs')
        : files[0] || t('原始数据', 'Original data')
    const fullTitle = item.op_id ? item.full_title || item.title : files.join(t('、', ', '))
    const canFold = item.children.some((child) =>
      solo ? child.runs.includes(n.id) : !term || shown.has(child.id),
    )
    const status =
      !item.op_id || run.evidence?.[item.op_id]
        ? 'done'
        : run.stopped_step && run.stopped_step !== item.op_id
          ? 'skipped'
          : run.status
    const context = (e) =>
      openMenu(e, {
        qid: run.qid,
        title,
        fullTitle,
        run: run.id,
        at,
        branch: item.id,
        count: versions.length,
        version:
          versions.length > 1
            ? versions.indexOf(run) +
              1 +
              ' · ' +
              run.plan.name +
              (run.serial ? t(` · 第 ${run.serial} 次`, ` · Run ${run.serial}`) : '')
            : '',
      })
    return (
      <div className="pathBranch" key={item.id}>
        <div
          className={
            'pathRow ' + (active ? 'selected ' : '') + (hits.has(item.id) ? 'matched' : '')
          }
          onContextMenu={context}
        >
          {canFold ? (
            <button
              className="treeToggle"
              aria-label={(hidden ? t('展开 ', 'Expand ') : t('折叠 ', 'Collapse ')) + title}
              aria-expanded={!hidden}
              onClick={() => toggle(item.id)}
            >
              {hidden ? <ChevronRight /> : <ChevronDown />}
            </button>
          ) : (
            <i />
          )}
          <button
            className="treeTarget"
            aria-label={title}
            title={fullTitle + '　' + (statuses[status] || '')}
            aria-current={active ? 'step' : undefined}
            onClick={() => selectPath(at)}
          >
            <span className={'statusDot ' + status} />
            <span className="min-w-0 truncate">{title}</span>
            {item.op_id && status === 'failed' && (
              <small className="failedLabel">{t('失败', 'Failed')}</small>
            )}
            {run.favorite && !item.children.length && (
              <Star size={12} fill="#ecb546" color="#ecb546" />
            )}
            {hidden &&
              !active &&
              run.id === n?.id &&
              p.slice?.steps.some((g) => g.id === item.id) && (
                <small>{t('含当前步骤', 'Active step inside')}</small>
              )}
          </button>
          {!solo && versions.length > 1 && (
            <span className="versionPicker">
              <span aria-hidden="true">v{versions.indexOf(run) + 1}</span>
              <ChevronDown aria-hidden="true" />
              <select
                className="runChoice"
                aria-label={title + t(' 运行版本', ' run versions')}
                title={t(
                  `第 ${versions.indexOf(run) + 1} 个版本，共 ${versions.length} 个版本`,
                  `Version ${versions.indexOf(run) + 1} of ${versions.length}`,
                )}
                value={run.id}
                onChange={(e) => {
                  const run_id = e.target.value
                  if (term && preferred.has(item.id) && preferred.get(item.id) !== run_id)
                    clearQuery('')
                  selectPath({ ...at, run_id })
                }}
              >
                {versions.map((v, i) => (
                  <option key={v.id} value={v.id}>
                    {i + 1} · {v.plan.name} · {statuses[v.status]} {v.created}
                  </option>
                ))}
              </select>
            </span>
          )}
          <button
            className="rowMenu"
            aria-label={t('更多操作 ', 'More actions for ') + title}
            title={t('更多操作', 'More actions')}
            onClick={context}
          >
            <MoreHorizontal />
          </button>
          <input
            type="checkbox"
            title={t('加入分支对比', 'Add to comparison')}
            aria-label={t('比较 ', 'Compare ') + title}
            checked={compare.some((v) => same(v, at))}
            onChange={(e) =>
              setCompare(e.target.checked ? [...compare, at] : compare.filter((v) => !same(v, at)))
            }
          />
        </div>
        {!hidden && canFold && <div className="treeChildren">{item.children.map(branch)}</div>}
      </div>
    )
  }
  return (
    <div className="historyTree" ref={pane}>
      {dialogs}
      {!!p.tree.length && (
        <div className={'historySearch' + (solo ? ' inBranch' : '')}>
          <Search />
          <input
            type="text"
            placeholder={
              solo
                ? t('查找全部历史', 'Search all history')
                : t('查找问题或步骤', 'Find a question or step')
            }
            title={t(
              '按问题、步骤或文件名查找，Enter 跳到下一个匹配，Shift + Enter 返回上一个',
              'Search by question, step or filename. Press Enter for the next match or Shift + Enter for the previous match.',
            )}
            aria-label={t('查找问题或步骤', 'Find a question or step')}
            value={query}
            onChange={(e) => clearQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.stopPropagation()
                clearQuery('')
              }
              if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                e.preventDefault()
                jump(e.shiftKey)
              }
            }}
          />
          {query ? (
            <>
              {!!targets.length && (
                <button
                  className="hitCount"
                  title={t(
                    `共 ${targets.length} 处匹配，跳到下一处`,
                    `${targets.length} ${targets.length === 1 ? 'match' : 'matches'}. Jump to next`,
                  )}
                  onClick={() => jump(false)}
                >
                  {targets.length}
                  <ChevronDown />
                </button>
              )}
              <button title={t('清空查找', 'Clear search')} onClick={() => clearQuery('')}>
                <X />
              </button>
            </>
          ) : (
            <>
              {canFocus && (
                <button
                  className="branchFocus"
                  aria-pressed={solo}
                  title={
                    solo
                      ? t('显示全部历史', 'Show all history')
                      : t('只看当前分支', 'Show only this branch')
                  }
                  onClick={() => {
                    setSearchFolded(new Set())
                    showBranch(!solo)
                  }}
                >
                  {solo ? (
                    <>
                      <ListTree /> {t('全部', 'All')}
                    </>
                  ) : (
                    <GitBranch />
                  )}
                </button>
              )}
              {!solo && (
                <button
                  title={
                    allFolded
                      ? t('展开所有问题', 'Expand all questions')
                      : t('折叠所有问题', 'Collapse all questions')
                  }
                  onClick={bulk}
                >
                  {allFolded ? <ListTree /> : <ListCollapse />}
                </button>
              )}
            </>
          )}
        </div>
      )}
      {term && !targets.length && (
        <p className="muted text-xs text-center py-3" role="status">
          {t('未找到匹配的分析', 'No matching analyses')}
        </p>
      )}
      {p.tree
        .filter((q) => (solo ? q.id === n.qid : !term || shown.has(q.id)))
        .map((q) => (
          <div key={q.id}>
            <button
              className="treeQuestion"
              onContextMenu={(e) =>
                openMenu(e, {
                  qid: q.id,
                  title: q.title,
                  fullTitle: q.full_title,
                })
              }
              aria-expanded={!hiddenAt(q.id)}
              onClick={() => toggle(q.id)}
            >
              {hiddenAt(q.id) ? <ChevronRight /> : <ChevronDown />}
              <b title={t('固定 ID ', 'Permanent ID ') + q.id}>{p.question_numbers[q.id]}</b>
              <span className="truncate" title={q.full_title || q.title}>
                {q.title}
              </span>
            </button>
            {!hiddenAt(q.id) && (
              <>
                {q.roots.map(branch)}
                {q.drafts
                  .filter((id) => !solo && (!term || shown.has(id)))
                  .map((id) => {
                    const v = index.get(id)
                    return (
                      <button
                        key={id}
                        onContextMenu={(e) =>
                          openMenu(e, {
                            qid: q.id,
                            title: v.plan.name,
                            run: id,
                          })
                        }
                        onClick={() => focus(v)}
                        className={'pathDraft ' + (n?.id === id ? 'selected' : '')}
                      >
                        <GitBranch />
                        <span className="truncate" title={v.plan.full_name || v.plan.name}>
                          {v.incomplete
                            ? systemText(v.plan.name)
                            : english() || /^[\x20-\x7E]+$/.test(v.plan.name)
                              ? v.plan.name
                              : label(v.plan.name, 12)}
                        </span>
                        <small>{statuses[v.status]}</small>
                      </button>
                    )
                  })}
              </>
            )}
          </div>
        ))}
    </div>
  )
}
