import { t, english, systemText } from './i18n'
import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, Plus, Save, Sparkles, SquarePen, Trash2 } from 'lucide-react'
import { api, Field, Modal, useLab } from './common'

const emptyStep = () => ({
  title: '',
  detail: '',
  why: '',
  risk: '',
  formula: '',
  symbols: {},
  preview: { op: 'custom' },
  operations: [],
})

function editable(step) {
  return {
    ...emptyStep(),
    ...step,
    symbolText: Object.entries(step.symbols || {})
      .map(([k, v]) => k + ' = ' + v)
      .join('\n'),
  }
}

function editablePlan(node) {
  return {
    ...node.plan,
    name: node.plan.full_name || node.plan.name,
    steps: node.plan.steps.map(editable),
    packages: node.plan.packages || [],
  }
}

// Only use the runs recorded on this path. Other branches can have the same stage numbers.
function stageChoices(active, nodes, options) {
  const roadmap = active.roadmap
  if (options.ref || options.new || !(roadmap?.stages?.length > 1)) return []
  if (!active.folder) return [active]
  const byId = new Map<string, any>(nodes.map((node) => [node.id, node]))
  const earlier = (roadmap.completed || []).flatMap(({ run_id }, i) => {
    const node = byId.get(run_id)
    return node?.status === 'done' &&
      node.folder &&
      node.plan &&
      node.qid === active.qid &&
      node.roadmap?.index === i &&
      i < roadmap.index
      ? [node]
      : []
  })
  return [...earlier, active]
}

function stageLabel(node) {
  const { index, stages } = node.roadmap
  return (english() ? `Stage ${index + 1}` : `第 ${index + 1} 阶段`) + ' · ' + stages[index].title
}

function stageHint(index, fromRoot, locked) {
  if (fromRoot)
    return t(
      '已展开沿用步骤，采纳后将从原始数据重算。原分支和后续结果保留。',
      'Approving this plan will rerun the expanded steps from the original data. The original branch and its later results will be kept.',
    )
  const reuse =
    index > 0
      ? t(
          `若${index === 1 ? '第 1 阶段' : `前 ${index} 个阶段`}的结果可用，将直接沿用，`,
          `If results from ${index === 1 ? 'stage 1' : `stages 1–${index}`} are available, they will be reused. `,
        )
      : ''
  return (
    reuse +
    t(
      `第 ${index + 1} 阶段从改动处开始重算。原分支和后续结果保留。`,
      `Stage ${index + 1} will rerun from the first changed step. The original branch and later results are kept.`,
    ) +
    (locked
      ? t(
          '请先保存或放弃修改，再切换阶段。',
          ' Save or discard your edits before switching stages.',
        )
      : '')
  )
}

function stageTarget(node, options: any = {}) {
  const opId = options.changeOp || options.at?.op_id
  const position = opId && node.ops?.findIndex((op) => op.id === opId)
  let offset = node.prefix?.length || 0
  const index =
    position >= offset
      ? node.plan.steps.findIndex((step) => {
          offset += step.operations?.length || 1
          return position < offset
        })
      : -1
  return {
    ...options,
    stageId: node.id,
    stageRevision: node.revision,
    at: {
      run_id: node.id,
      op_id: node.ops?.find((op) => op.id === options.at?.op_id)?.id,
    },
    prefixIndex: undefined,
    index,
  }
}

function initialTarget(choices, active, options) {
  if (!choices.length || !active.folder) return options
  const current = { ...options, stageId: active.id, stageRevision: active.revision }
  const opId = options.changeOp || options.at?.op_id
  if (!opId || !active.prefix?.some((op) => op.id === opId)) return current
  const owner = choices.find((node) =>
    node.ops?.slice(node.prefix?.length || 0).some((op) => op.id === opId),
  )
  return owner ? stageTarget(owner, options) : current
}

function asStep({ symbolText, ...step }) {
  const original = Object.entries(step.symbols || {})
    .map(([k, v]) => k + ' = ' + v)
    .join('\n')
  if (original === symbolText) return step
  const lines = symbolText.split('\n').filter((line) => line.trim())
  const pairs = lines.map((line) => {
    const sep = line.indexOf('=')
    if (sep <= 0 || !line.slice(0, sep).trim() || !line.slice(sep + 1).trim())
      throw Error(
        t(
          '每行填写一个符号及含义，用等号分隔。',
          'Enter one symbol and its meaning per line, separated by an equals sign.',
        ),
      )
    return [line.slice(0, sep).trim(), line.slice(sep + 1).trim()]
  })
  return { ...step, symbols: Object.fromEntries(pairs) }
}

export function PlanEditor({ initial: options, close }) {
  const {
    p,
    n: active,
    cfg,
    draft,
    reload,
    task,
    focus,
    notify,
    setModal,
    planDraft,
    editPlanDraft,
    draftFile,
  } = useLab()
  const [saved] = useState(planDraft)
  const opening = saved?.initial || options
  const choices = useMemo(() => stageChoices(active, p.nodes, opening), [active, p.nodes, opening])
  const [initial, setInitial] = useState(
    () => saved?.initial || initialTarget(choices, active, options),
  )
  const target = choices.find((node) => node.id === initial.stageId)
  const unavailable = !!initial.stageId && (!target || target.revision !== initial.stageRevision)
  const n = target || active
  const [manual, mode] = useState(
    saved?.manual ?? (!initial.ref && (!cfg.enabled || !!initial.manual)),
  )
  const [request, prompt] = useState(saved?.request ?? initial.message ?? '')
  const [error, warn] = useState('')
  const [index, select] = useState<number>(saved?.index ?? initial.index ?? -1)
  const [fromRoot, recompute] = useState(saved?.fromRoot ?? false)
  const [base] = useState(() => editablePlan(n))
  const [plan, set] = useState(saved?.plan || base)
  const original = useRef(base)
  const dismissDraft = () => {
    editPlanDraft(null)
    close()
  }
  const [confirm, askToDiscard] = useState<'close' | 'submit' | ''>('')
  function changed() {
    return plan !== original.current && JSON.stringify(plan) !== JSON.stringify(original.current)
  }
  const dirty = unavailable || changed() || request !== (initial.message || '')
  useEffect(() => {
    editPlanDraft(dirty ? { initial, manual, request, index, fromRoot, plan } : null)
  }, [initial, manual, request, index, fromRoot, plan])
  function switchStage(id) {
    const next = choices.find((node) => node.id === id)
    if (!next || dirty || fromRoot) return
    original.current = editablePlan(next)
    set(original.current)
    setInitial(stageTarget(next))
    select(-1)
    prompt('')
    warn('')
  }
  const dismiss = () => {
    if (dirty) askToDiscard('close')
    else dismissDraft()
  }
  const prefix = !fromRoot ? n.prefix || [] : []
  const steps = plan.steps
  const step = steps[index]
  const update = (changes) => {
    set({ ...plan, ...changes, ...('name' in changes ? { short_title: '' } : {}) })
    warn('')
  }
  const change = (changes) => {
    const next = { ...step, ...changes }
    if ('title' in changes) next.short_title = ''
    // A previous operation override or preview would silently supersede the edited rules.
    if ('detail' in changes || ('title' in changes && next.operations?.length === 1))
      next.operations = []
    if ('detail' in changes) next.preview = { op: 'custom' }
    update({ steps: steps.map((s, i) => (i === index ? next : s)) })
  }
  function move(delta: number) {
    const next = [...steps]
    const to = index + delta
    next.splice(to, 0, ...next.splice(index, 1))
    update({ steps: next })
    select(to)
  }
  function includePrefix() {
    const prior = prefix.map((op) => editable({ ...op.step, operations: [] }))
    update({ steps: [...prior, ...steps] })
    select(initial.prefixIndex ?? -1)
    recompute(true)
  }
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.isComposing || document.querySelector('.error, .overlay.high'))
        return
      e.stopImmediatePropagation()
      if (confirm) askToDiscard('')
      else dismiss()
    }
    window.addEventListener('keydown', escape, true)
    return () => window.removeEventListener('keydown', escape, true)
  })
  const save = () => {
    if (!plan.name.trim()) {
      select(-1)
      return warn(t('请填写方案名称。', 'Enter a plan name.'))
    }
    const missing = steps.findIndex((s) => !s.title.trim() || !s.detail.trim())
    if (missing >= 0) {
      select(missing)
      return warn(t('请填写步骤名称和计算规则。', 'Enter a step name and calculation rules.'))
    }
    const normalized: any[] = []
    for (const [i, s] of steps.entries()) {
      try {
        normalized.push(asStep(s))
      } catch (e: any) {
        select(i)
        return warn(systemText(e.message))
      }
    }
    if (plan.packages.some((pkg) => !pkg.name.trim())) {
      select(-1)
      return warn(
        t('请填写依赖名称或移除空白项。', 'Enter a package name or remove the empty entry.'),
      )
    }
    task(t('保存草稿', 'Save draft'), async () => {
      const result = await api('manualPlan', {
        node_id: n.id,
        instance: p.instance,
        revision: initial.stageRevision ?? n.revision,
        plan: { ...plan, steps: normalized },
        from_root: fromRoot,
        origin_at: initial.at,
      })
      const state = await reload()
      dismissDraft()
      if (result.id !== n.id)
        focus(
          state.nodes.find((node) => node.id === result.id),
          'plan',
          true,
        )
      notify(
        n.folder
          ? t('已另存为新草稿，原分析保留', 'New draft saved. The original analysis is unchanged.')
          : t('草稿已保存', 'Draft saved'),
      )
    })
  }
  const submitPrompt = async () => {
    const submitted = await draft({
      question: n.question,
      parent: n.id,
      request: request.trim(),
      origin_at: initial.at,
      ref: initial.ref,
      reuse: !!initial.ref,
      change_op: initial.changeOp,
    })
    if (submitted) dismissDraft()
  }
  if (confirm) {
    return (
      <Modal
        title={
          confirm === 'submit'
            ? t('当前修改尚未保存', 'You have unsaved changes')
            : t('要放弃未保存的修改吗？', 'Discard unsaved changes?')
        }
        close={() => askToDiscard('')}
      >
        <p>
          {confirm === 'submit'
            ? t(
                'AI 只会使用已保存的方案。请先保存要保留的修改。',
                'AI uses the saved plan. Save any manual edits you want to keep first.',
              )
            : t(
                '保留输入后，可从底栏继续编辑。原方案和结果不变。',
                'Keep edits to resume from the bottom bar. The original plan and results stay intact.',
              )}
        </p>
        <div className="end mt-4">
          <button className="outline" autoFocus onClick={() => askToDiscard('')}>
            {t('继续编辑', 'Keep editing')}
          </button>
          {confirm === 'submit' ? (
            <button className="primary" onClick={submitPrompt}>
              {t('放弃手动修改并生成', 'Discard edits and generate')}
            </button>
          ) : (
            <>
              <button className="soft purgeText" onClick={dismissDraft}>
                {t('放弃修改', 'Discard edits')}
              </button>
              <button className="primary" onClick={close}>
                {t('保留输入', 'Keep changes')}
              </button>
            </>
          )}
        </div>
      </Modal>
    )
  }
  return (
    <Modal
      wide={!!manual}
      title={
        initial.ref
          ? t('从所选输出继续', 'Continue from selected output')
          : t('修改方案', 'Edit plan')
      }
      close={dismiss}
    >
      {(dirty || saved) && (
        <p className="muted mb-3">
          {saved && t('已恢复上次编辑。', 'Restored your last edits. ')}
          {draftFile?.local && !draftFile.error
            ? draftFile.dirty || draftFile.saving
              ? t('正在保存本机草稿…', 'Saving a local draft… ')
              : t('已保留本机草稿。', 'Draft saved on this device. ')
            : t('仅在当前窗口保留。', 'Changes are available only in this window. ')}
        </p>
      )}
      {unavailable ? (
        <div className="warning mb-3" role="alert">
          {t(
            '原阶段不可用，请先复制修改内容，再选择阶段。',
            'Stage unavailable. Copy your changes before choosing another stage.',
          )}
        </div>
      ) : (
        choices.length > 0 && (
          <Field
            label={t('修改阶段', 'Stage to edit')}
            hint={stageHint(n.roadmap.index, manual && fromRoot, choices.length > 1 && dirty)}
          >
            {choices.length > 1 ? (
              <select
                aria-label={t('修改阶段', 'Stage to edit')}
                value={n.id}
                disabled={dirty || fromRoot}
                onChange={(e) => switchStage(e.target.value)}
              >
                {choices.map((node) => (
                  <option key={node.id} value={node.id}>
                    {stageLabel(node)}
                  </option>
                ))}
              </select>
            ) : (
              <div>{stageLabel(n)}</div>
            )}
          </Field>
        )
      )}
      {!initial.ref && (
        <div className="tabs mb-4">
          <button
            className={!manual ? 'on' : ''}
            aria-pressed={!manual}
            onClick={() => mode(false)}
          >
            <Sparkles /> {t('AI 修改', 'Edit with AI')}
          </button>
          <button className={manual ? 'on' : ''} aria-pressed={!!manual} onClick={() => mode(true)}>
            <SquarePen /> {t('手动修改', 'Edit manually')}
          </button>
        </div>
      )}
      {!manual ? (
        <>
          <Field
            label={t('希望做哪些调整？', 'What would you like to change?')}
            hint={t(
              '基于已保存的方案修改，采纳后运行。',
              'Revisions use the saved plan and run after approval.',
            )}
          >
            <textarea rows={5} autoFocus value={request} onChange={(e) => prompt(e.target.value)} />
          </Field>
          <div className="end">
            {cfg.enabled ? (
              <button
                className="primary"
                disabled={unavailable || !request.trim()}
                onClick={() => (changed() ? askToDiscard('submit') : submitPrompt())}
              >
                <Sparkles /> {t('生成新方案', 'Generate plan')}
              </button>
            ) : (
              <button
                className="primary"
                onClick={() => {
                  close()
                  setModal('settings')
                }}
              >
                {t('启用模型', 'Enable model')}
              </button>
            )}
          </div>
        </>
      ) : (
        <>
          <div className="planEditor">
            <nav aria-label={t('编辑方案', 'Edit plan')}>
              <button aria-current={index < 0} onClick={() => select(-1)}>
                {t('方案信息', 'Plan details')}
              </button>
              {!!prefix.length && !unavailable && (
                <button className="prefixEdit" onClick={includePrefix}>
                  {english()
                    ? `Edit ${prefix.length} reused ${prefix.length === 1 ? 'step' : 'steps'}`
                    : `编辑沿用的 ${prefix.length} 步`}
                  {choices.length > 0 && t('（从头重算）', ' (rerun from scratch)')}
                </button>
              )}
              {steps.map((s, i) => (
                <button key={i} type="button" aria-current={i === index} onClick={() => select(i)}>
                  <span>{i + 1 + prefix.length}</span>
                  <span className="truncate">{s.title || t('未命名步骤', 'Untitled step')}</span>
                </button>
              ))}
              <button
                className="link"
                onClick={() => {
                  update({ steps: [...steps, editable(emptyStep())] })
                  select(steps.length)
                }}
              >
                <Plus size={15} /> {t('添加步骤', 'Add step')}
              </button>
            </nav>
            <section key={index}>
              {step ? (
                <>
                  <div className="row gap-2 mb-3">
                    <h3 className="mr-auto">
                      {english()
                        ? `Step ${index + prefix.length + 1}`
                        : `第 ${index + prefix.length + 1} 步`}
                    </h3>
                    <button
                      className="icon"
                      title={t('上移步骤', 'Move step up')}
                      disabled={index === 0}
                      onClick={() => move(-1)}
                    >
                      <ArrowUp />
                    </button>
                    <button
                      className="icon"
                      title={t('下移步骤', 'Move step down')}
                      disabled={index === steps.length - 1}
                      onClick={() => move(1)}
                    >
                      <ArrowDown />
                    </button>
                    <button
                      className="soft purgeText"
                      disabled={steps.length === 1}
                      onClick={() => {
                        update({ steps: steps.filter((_, i) => i !== index) })
                        select(Math.min(index, steps.length - 2))
                      }}
                    >
                      <Trash2 size={15} /> {t('删除步骤', 'Delete step')}
                    </button>
                  </div>
                  <Field label={t('步骤名称', 'Step name')}>
                    <input value={step.title} onChange={(e) => change({ title: e.target.value })} />
                  </Field>
                  <Field
                    label={t('字段、计算规则和参数', 'Fields, calculation rules and parameters')}
                    hint={
                      step.operations?.length > 1
                        ? t(
                            '直接修改计算规则会替换本步的所有子操作。如需分别编辑，请先拆开。',
                            'Changing the rules replaces all operations in this step. Split the step first to edit them separately.',
                          )
                        : ''
                    }
                  >
                    <textarea
                      rows={4}
                      value={step.detail}
                      onChange={(e) => change({ detail: e.target.value })}
                    />
                  </Field>
                  {step.operations?.length > 1 && (
                    <button
                      className="link mb-3"
                      onClick={() => {
                        const parts = step.operations.map((part) =>
                          editable({
                            ...step,
                            title: part.title || step.title,
                            short_title: part.short_title || '',
                            detail: part.detail || step.detail,
                            operations: [],
                            preview: { op: 'custom' },
                          }),
                        )
                        update({
                          steps: [...steps.slice(0, index), ...parts, ...steps.slice(index + 1)],
                        })
                      }}
                    >
                      {english()
                        ? `Split into ${step.operations.length} steps`
                        : `拆为 ${step.operations.length} 个独立步骤`}
                    </button>
                  )}
                  <Field label={t('选择依据', 'Why this step?')}>
                    <textarea
                      rows={2}
                      value={step.why}
                      onChange={(e) => change({ why: e.target.value })}
                    />
                  </Field>
                  <Field label={t('风险与局限', 'Risks and limitations')}>
                    <textarea
                      rows={2}
                      value={step.risk}
                      onChange={(e) => change({ risk: e.target.value })}
                    />
                  </Field>
                  <details open={!!step.formula || !!step.symbolText}>
                    <summary>{t('公式与符号', 'Formula and symbols')}</summary>
                    <Field label={t('公式（LaTeX）', 'Formula (LaTeX)')}>
                      <textarea
                        rows={2}
                        value={step.formula}
                        onChange={(e) => change({ formula: e.target.value })}
                      />
                    </Field>
                    <Field
                      label={t('符号含义', 'Symbols')}
                      hint={t(
                        '每行填写一个符号 = 含义',
                        'One per line, in the form symbol = meaning',
                      )}
                    >
                      <textarea
                        value={step.symbolText}
                        onChange={(e) => change({ symbolText: e.target.value })}
                      />
                    </Field>
                  </details>
                </>
              ) : (
                <>
                  <Field label={t('方案名称', 'Plan name')}>
                    <input value={plan.name} onChange={(e) => update({ name: e.target.value })} />
                  </Field>
                  {Object.entries({
                    summary: t('方案概述', 'Summary'),
                    focus: t('分析目标与假设', 'Goals and assumptions'),
                    cleaning: t('数据处理方式', 'Data preparation'),
                  }).map(([key, title]) => (
                    <Field key={key} label={title}>
                      <textarea
                        rows={2}
                        value={plan[key] || ''}
                        onChange={(e) => update({ [key]: e.target.value })}
                      />
                    </Field>
                  ))}
                  <div className="sectionTitle">
                    <strong>{t('额外依赖', 'Additional packages')}</strong>
                    <button
                      className="link"
                      onClick={() =>
                        update({ packages: [...plan.packages, { name: '', purpose: '' }] })
                      }
                    >
                      {t('添加依赖', 'Add package')}
                    </button>
                  </div>
                  {plan.packages.map((pkg, i) => (
                    <div className="row gap-2 mb-2" key={i}>
                      {['name', 'purpose'].map((k) => (
                        <input
                          key={k}
                          aria-label={
                            k === 'name' ? t('依赖名称', 'Package name') : t('用途', 'Purpose')
                          }
                          placeholder={
                            k === 'name'
                              ? t('PyPI 包名', 'PyPI package name')
                              : t('用途', 'Purpose')
                          }
                          value={pkg[k]}
                          onChange={(e) =>
                            update({
                              packages: plan.packages.map((v, j) =>
                                j === i ? { ...v, [k]: e.target.value } : v,
                              ),
                            })
                          }
                        />
                      ))}
                      <button
                        title={t('移除依赖', 'Remove package')}
                        className="icon"
                        onClick={() =>
                          update({ packages: plan.packages.filter((_, j) => j !== i) })
                        }
                      >
                        <Trash2 />
                      </button>
                    </div>
                  ))}
                </>
              )}
            </section>
          </div>
          {error && (
            <div role="alert" className="warning">
              {error}
            </div>
          )}
          <div className="row gap-3 mt-4">
            <small className="mr-auto">
              {fromRoot
                ? t(
                    '已展开沿用步骤，采纳后将从原始数据重算。',
                    'Reused steps are now editable. Approving this plan will rerun them from the original data.',
                  )
                : n.folder
                  ? t('原分析和结果会保留。', 'Your original analysis and results will be kept.')
                  : t('保存草稿无需调用模型。', 'Saving this draft does not call the model.')}
            </small>
            <button className="outline" onClick={dismiss}>
              {t('取消', 'Cancel')}
            </button>
            <button className="primary" onClick={save} disabled={unavailable}>
              <Save size={15} />{' '}
              {n.folder ? t('另存为新草稿', 'Save as new draft') : t('保存草稿', 'Save draft')}
            </button>
          </div>
        </>
      )}
    </Modal>
  )
}
