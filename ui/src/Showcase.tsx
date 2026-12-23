import { t, systemText, english } from './i18n'
import { useState } from 'react'
import {
  Bird,
  Plane,
  Building2,
  Activity,
  ChevronRight,
  FlaskConical,
  ChartNoAxesCombined,
} from 'lucide-react'
import { format, Modal, useLab } from './common'

const cases = () => [
  {
    key: 'penguins',
    title: t('企鹅体重比较', 'Penguin body mass'),
    detail: t('344 条记录，分物种汇总', '344 records grouped by species'),
    steps: t('1 步', '1 step'),
    Icon: Bird,
  },
  {
    key: 'flights',
    title: t('纽约航班延误', 'New York flight delays'),
    detail: t('33.7 万条航班，关联 16 家航司', '336,776 flights across 16 airlines'),
    steps: t('5 步', '5 steps'),
    Icon: Plane,
  },
  {
    key: 'bearing',
    title: t('轴承振动信号', 'Bearing vibration'),
    detail: t('两路信号，每路 243,938 个采样点', 'Two signals with 243,938 samples each'),
    steps: 'MAT',
    Icon: Activity,
  },
  {
    key: 'grunfeld',
    title: t('企业投资与固定效应', 'Corporate investment'),
    detail: t('10 家企业，20 年面板数据', '10 firms over 20 years'),
    steps: t('4 阶段', '4 stages'),
    Icon: Building2,
  },
]

export function ExampleList() {
  const { open, cfg } = useLab()
  const available = cases().filter(({ key }) => cfg.available_cases?.includes(key) ?? true)
  return (
    <section>
      <h2 className="row gap-2 mb-5">
        <ChartNoAxesCombined />
        {t('真实分析示例', 'Real-world examples')}
      </h2>
      <div className="caseList">
        {available.map(({ key, title, detail, steps, Icon }) => (
          <button key={key} onClick={() => open({ case: key })}>
            <Icon size={21} />
            <span>
              <b>{title}</b>
              <small>{detail}</small>
            </span>
            <small className="ml-auto shrink-0">{steps}</small>
            <ChevronRight size={15} />
          </button>
        ))}
      </div>
      <p className="caseHint">
        {available.length
          ? t('查看示例无需调用模型。', 'View saved results in Chinese without a model call.')
          : t(
              '未安装示例。可用合成数据练习。',
              'No examples installed. Try the practice data below.',
            )}
      </p>
      <button className="link text-sm mt-3" onClick={() => open({ demo: true })}>
        <FlaskConical size={15} />
        <span>{t('打开示例项目', 'Open practice project')}</span>
        {t('（本机生成练习数据）', ' (locally generated practice data)')}
      </button>
    </section>
  )
}

const englishNotes = {
  penguins: [
    '342 records have a body mass measurement. Gentoo penguins had the highest mean mass at about 5,076 g. The counts and means were independently checked for all three species.',
    'The first exploration timed out. A new attempt succeeded after one script correction.',
  ],
  flights: [
    'Joining airline names preserved every flight. The 327,346 recorded arrival delays averaged 6.895 minutes. Counts, means and plotted values were checked for all 16 carriers.',
    '1,175 flights have a departure time but no arrival delay. This alone cannot establish cancellation or diversion. Speed in the original exploration is in miles per hour.',
  ],
  bearing: [
    'Both channels have 243,938 samples. The independently calculated RMS was 0.073764 at the drive end and 0.084673 at the fan end. The recorded speed was 1,796 rpm.',
    'The model received the variable list. Local calculations used both complete signals. The chart shows the first 300 samples. The first run stopped due to an intermediate table format error. The revised table requirements resolved it.',
  ],
  grunfeld: [
    'With firm fixed effects, the coefficients for value and capital were 0.110124 and 0.310065. Firm indicators and within-firm demeaning yielded the same coefficients and conventional standard errors.',
    'The first attempt at stage 3 could not access earlier estimates. Stages 3 and 4 completed after that issue was fixed. The failed attempt is still in the history.',
  ],
}

export function CaseRecord() {
  const { p, setModal, focus } = useLab()
  const [tab, setTab] = useState(0)
  const c = p.showcase
  const notes = english() && Object.hasOwn(englishNotes, c.key) ? englishNotes[c.key] : undefined
  const runs = c.run_ids.map((id) => p.nodes.find((n) => n.id === id)).filter(Boolean)
  const close = () => setModal('')
  const total = (key) => c.requests.reduce((sum, row) => sum + row[key], 0)
  return (
    <Modal title={p.name + t(' · 实测记录', ' · Case notes')} close={close} wide>
      <div className="caseRecord">
        <div className="row spread gap-2 flex-wrap">
          <span>{c.source}</span>
          <small>{c.model}</small>
        </div>
        <div className="tabs">
          {[t('结果复核', 'Results'), t('自主探索', 'Exploration'), t('请求记录', 'Requests')].map(
            (label, index) => (
              <button
                key={index}
                className={tab === index ? 'on' : ''}
                onClick={() => setTab(index)}
              >
                {label}
              </button>
            ),
          )}
        </div>
        {tab === 0 && (
          <>
            <p className="callout">{notes?.[0] || c.finding}</p>
            {notes && <small>Saved questions and results retain their original language.</small>}
            {runs.map((n) => {
              const stage = n.roadmap
              const failed = n.status === 'failed'
              return (
                <button
                  className="caseRun"
                  key={n.id}
                  onClick={() => {
                    close()
                    focus(n)
                  }}
                >
                  <span>
                    {stage
                      ? t('第 ', 'Stage ') +
                        (stage.index + 1) +
                        t(' 阶段　', ' · ') +
                        stage.stages[stage.index].title
                      : n.plan.full_name || n.plan.name}
                  </span>
                  <small className={failed ? 'text-amber-700' : 'accent'}>
                    {failed
                      ? t('首次未完成', 'Initial attempt failed')
                      : t('查看结果', 'View results')}
                  </small>
                  <ChevronRight size={15} />
                </button>
              )
            })}
            <p className="mt-4">{notes?.[1] || c.note}</p>
            <details className="mt-4">
              <summary>{t('原始问题与数据来源', 'Original question and sources')}</summary>
              <p>{runs[0]?.question}</p>
              {Object.entries(c.sources).map(([name, url]) => (
                <p key={name} className="break-all text-sm">
                  {name}　{String(url)}
                </p>
              ))}
            </details>
          </>
        )}
        {tab === 1 && (
          <>
            <p>
              {t('未指定探索方向。下方是当时生成的', 'Open-ended exploration produced')}{' '}
              {c.items.length} {t('条建议和', 'suggestions and')} {c.findings.length}{' '}
              {t('项发现。', 'findings.')}
            </p>
            {c.items.map((item) => (
              <details className="caseItem" key={item.question}>
                <summary>{item.question}</summary>
                <p>{item.reason}</p>
                <p>
                  {t('预期输出', 'Expected output ')}　{item.expected}
                </p>
                {c.findings
                  .filter((f) => item.evidence_ids?.includes(f.id))
                  .map((f) => (
                    <p key={f.id} className="accent">
                      {f.id}　{f.text}
                    </p>
                  ))}
              </details>
            ))}
            <details className="caseItem">
              <summary>{t('全部检查与计算指标', 'All checks and computed metrics')}</summary>
              {c.findings.map((f) => (
                <p key={f.id}>
                  {f.id}　{f.text}
                </p>
              ))}
            </details>
          </>
        )}
        {tab === 2 && (
          <>
            <p>
              {t('共收到', 'Received')} {c.requests.length}{' '}
              {t('次成功响应，累计输入', 'successful responses, using')} {format(total('input'))}{' '}
              {t('tokens，输出', 'input tokens and')} {format(total('output'))}{' '}
              {t('tokens。', 'output tokens.')}
            </p>
            <p>
              {t(
                '仅发送数据结构或摘要。耗时仅含已收到响应的模型请求，包括重试，未计入本地计算时间。',
                'Only data structure or summaries were sent. Time covers model responses and retries, excluding local computation.',
              )}
            </p>
            <table className="w-full text-right">
              <thead>
                <tr>
                  <th>{t('任务', 'Task')}</th>
                  <th>{t('消息字节', 'Bytes')}</th>
                  <th>{t('输入 tokens', 'Input tokens')}</th>
                  <th>{t('输出 tokens', 'Output tokens')}</th>
                  <th>{t('秒', 'Seconds')}</th>
                </tr>
              </thead>
              <tbody>
                {c.requests.map((r, i) => (
                  <tr key={i}>
                    <td>
                      {r.kind === 'explore'
                        ? t('自主探索', 'Exploration')
                        : t('指定分析', 'Analysis')}
                    </td>
                    <td>{format(r.user_bytes)}</td>
                    <td>{format(r.input)}</td>
                    <td>{format(r.output)}</td>
                    <td>{r.seconds.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>
    </Modal>
  )
}
