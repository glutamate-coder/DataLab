import { t, english, systemText } from './i18n'
import { useState, useEffect } from 'react'
import { api, useLab, format, Md, statuses } from './common'
import { Star, X } from 'lucide-react'
import { same } from './paths'

function comparisonWarning(message: string) {
  if (!english()) return message
  switch (message) {
    case '已确认的分析条件不同。请先核对各分支的口径。':
      return 'Confirmed conditions differ. Check the definitions used in each branch first.'
    case '输入版本、分析阶段或统计目标可能不同。请核对样本、单位和差值方向，不直接计算差异。':
      return 'Input versions, analysis stages or goals may differ. Check the samples, units and direction of comparison before calculating differences.'
    case '样本定义、预处理或行数不同。仅并列展示，不直接计算差异。':
      return 'Sample definitions, preprocessing or row counts differ. Results are shown side by side without calculating differences.'
    default:
      return systemText(message)
  }
}

export function PathCompare() {
  const {
    p,
    setP,
    compare,
    setCompare,
    selectPath,
    task,
    setError,
    cfg,
    closeComparison,
    activities,
  } = useLab()
  const [data, set] = useState<any>()
  const target = JSON.stringify(compare.map((at) => [at.run_id, at.op_id || '']))
  const job = activities.find('comparison', target)
  const text = job?.text
  const working = job?.status === 'running'
  useEffect(() => {
    let alive = true
    if (compare.length < 2) {
      closeComparison()
      return
    }
    api('compare', { selections: compare, instance: p.instance })
      .then((x) => {
        if (alive) set(x)
      })
      .catch((e) => setError(systemText(e.message)))
    return () => {
      alive = false
    }
  }, [compare, p.paths.revision])
  if (!data) return <div className="page">{t('正在读取所选路径…', 'Loading paths…')}</div>
  const cols = data.columns
  const names = Array.from(new Set<string>(cols.flatMap((c) => Object.keys(c.metrics))))
  function row(title, f) {
    return (
      <tr key={title}>
        <th>{title}</th>
        {cols.map((c, i) => (
          <td key={i}>{f(c)}</td>
        ))}
      </tr>
    )
  }
  return (
    <div className="page">
      <div className="row spread">
        <h2>{t(`比较 ${cols.length} 条路径`, `Compare ${cols.length} paths`)}</h2>
        <button className="outline" onClick={closeComparison}>
          {t('返回流程', 'Back to workflow')}
        </button>
      </div>
      <p className="pathDiff">
        {t('共同步骤　', 'Shared steps · ')}
        {data.common.length
          ? data.common.map((o) => o.title).join(' → ')
          : t('从输入处分开', 'Separate from the start')}
      </p>
      {data.warnings.map((w) => (
        <p className="warning" key={w}>
          {comparisonWarning(w)}
        </p>
      ))}
      <div className="comparison">
        <table className="pathCompare">
          <tbody>
            {row(t('所选位置', 'Selection'), (c) => (
              <>
                <div className="row gap-2">
                  <button className="link" onClick={() => selectPath(c.at)}>
                    {p.question_numbers[c.at.qid]} /{' '}
                    {c.at.op_id ? c.title : t('原始输入', 'Original inputs')}
                  </button>
                  <button
                    className="mini ml-auto"
                    title={t('收藏这次运行', c.favorite ? 'Unstar this run' : 'Star this run')}
                    aria-pressed={!!c.favorite}
                    onClick={() =>
                      task(t('保存收藏', 'Updating favorite'), async () =>
                        setP(
                          await api('star', {
                            at: c.at,
                            value: !c.favorite,
                            instance: p.instance,
                          }),
                        ),
                      )
                    }
                  >
                    <Star fill={c.favorite ? '#edac37' : 'none'} />
                  </button>
                  <button
                    title={t('移出比较', 'Remove from comparison')}
                    className="mini"
                    onClick={() => setCompare(compare.filter((v) => !same(v, c.at)))}
                  >
                    <X />
                  </button>
                </div>
                <small>
                  A{c.branch} · {t(`第 ${c.serial} 次`, `Run ${c.serial}`)} ·{' '}
                  {statuses[c.status]} · {c.created}
                </small>
              </>
            ))}
            {row(t('分析问题', 'Question'), (c) => c.question)}
            {row(t('输入与版本', 'Inputs and versions'), (c) => c.inputs.join(t('、', ', ')))}
            {row(t('分叉后的步骤', 'Steps after branching'), (c) =>
              c.suffix.length
                ? c.suffix.map((s, i) => (
                    <p key={i}>
                      <b>{s.title}</b>　{s.detail}
                    </p>
                  ))
                : t('到此结束', 'Path ends here'),
            )}
            {row(
              t('样本与处理', 'Sample and processing'),
              (c) =>
                c.sample
                  .map((s: string) =>
                    english()
                      ? s.replace(
                          / · (\d+) 行$/,
                          (_, n) => ` · ${n} ${n === '1' ? 'row' : 'rows'}`,
                        )
                      : s,
                  )
                  .join(' → ') || t('未记录', 'Not recorded'),
            )}
            {cols.some((c) => c.decisions?.length) &&
              row(
                t('已确认的分支条件', 'Confirmed branch conditions'),
                (c) => c.decisions?.join(t('、', ', ')) || '—',
              )}
            {row(
              t('统计目标', 'Analysis goal'),
              (c) => c.goal || t('中间步骤', 'Intermediate step'),
            )}
            {names.map((k) => row(k, (c) => format(c.metrics[k] ?? '—')))}
            {row(t('结论', 'Conclusion'), (c) => c.answer || '—')}
            {row(t('检查与局限', 'Checks and limitations'), (c) => c.checks.join(' ') || '—')}
          </tbody>
        </table>
      </div>
      {cfg.enabled && (
        <button
          className="outline mt-4"
          disabled={working}
          onClick={() =>
            activities
              .run(
                {
                  kind: 'comparison',
                  title: t('解释分支差异', 'Explain branch differences'),
                  target,
                  selections: compare,
                  result: (text) => ({ text }),
                },
                () => api('explainComparison', { selections: compare, instance: p.instance }),
              )
              .catch(() => {})
          }
        >
          {working
            ? t('正在比较…', 'Comparing…')
            : t('让 AI 解释差异', 'Ask AI to explain differences')}
        </button>
      )}
      {job?.error && <p className="warning">{job.error}</p>}
      {!!text && <Md>{text}</Md>}
    </div>
  )
}
