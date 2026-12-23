import { useState } from 'react'
import { ArrowRight, BookOpen, FolderOpen } from 'lucide-react'
import { useLab } from './common'
import { t } from './i18n'

const topics = () => [
  {
    key: 'penguins',
    label: t('企鹅体重', 'Penguins'),
    title: t('哪种企鹅的平均体重最大？', 'Which penguin species weighs the most on average?'),
    detail: t(
      '打开示例，点「查看结果」，比较三种企鹅的平均体重。再展开「数据质量与局限」，看看为什么 344 条记录只用了 342 条。',
      'Select View results to compare the three species. Expand Data quality and limitations to learn why only 342 of 344 records were used.',
    ),
    action: t('打开企鹅示例', 'Open penguin example'),
  },
  {
    key: 'flights',
    label: t('航班延误', 'Flights'),
    title: t(
      '哪些航空公司的平均到达延误更长？',
      'Which airlines had longer average arrival delays?',
    ),
    detail: t(
      '打开示例，点「查看结果」，在图上查看各航司的平均延误。回到流程，沿着五个步骤查看航班表如何关联航司名称、处理缺失值并汇总。',
      'Open the example and select View results to compare airlines in the chart. Follow the five steps to see how airline names were joined, missing delays handled and averages calculated.',
    ),
    action: t('打开航班示例', 'Open flight example'),
  },
  {
    key: 'own',
    label: t('自己的数据', 'Your data'),
    title: t('从一个数据文件夹开始', 'Start with a folder of data'),
    detail: t(
      '选择含 CSV 或 Excel 文件的文件夹，在左侧勾选数据，点文件名预览。需要 AI 时，先设置模型，再输入问题并点「生成方案」。核对步骤后点「采纳并运行」。',
      'Open a folder with CSV or Excel files. Select the files on the left and click a name to preview it. For AI analysis, set up a model, ask a question and select Create plan. Review the steps before choosing Approve and run.',
    ),
  },
]

export function GettingStarted() {
  const { cfg, open, finishGuide, homeDialog } = useLab()
  const choices = topics().filter(({ key }) => key === 'own' || cfg.available_cases?.includes(key))
  const [selected, select] = useState(choices[0].key)
  const current = choices.find((item) => item.key === selected) || choices[0]
  return (
    <section className="gettingStarted" aria-labelledby="guideTitle">
      <div className="spread mb-5">
        <h2 id="guideTitle" className="row gap-2">
          <BookOpen />
          {t('新手指导', 'Getting started')}
        </h2>
        <button className="link" onClick={finishGuide}>
          {cfg.onboarding_seen ? t('收起指导', 'Close guide') : t('跳过指导', 'Skip guide')}
        </button>
      </div>
      <div className="guideSheet">
        {choices.length > 1 && (
          <div
            className="guideTopics"
            role="group"
            aria-label={t('选择入门主题', 'Choose a topic')}
          >
            {choices.map(({ key, label }) => (
              <button key={key} aria-pressed={key === current.key} onClick={() => select(key)}>
                {label}
              </button>
            ))}
          </div>
        )}
        <div aria-live="polite">
          <h3>{current.title}</h3>
          <p>{current.detail}</p>
        </div>
        <div className="row flex-wrap gap-4">
          {current.key === 'own' ? (
            <>
              <button className="outline" onClick={() => open({})}>
                <FolderOpen />
                {t('选择文件夹', 'Choose a folder')}
              </button>
              <button className="link" onClick={() => homeDialog('settings')}>
                {t('打开模型设置', 'Open model settings')}
                <ArrowRight />
              </button>
            </>
          ) : (
            <>
              <button className="outline" onClick={() => open({ case: current.key })}>
                {current.action}
                <ArrowRight />
              </button>
              <small>
                {t('可离线查看，无需配置模型', 'Offline results in Chinese. No model needed.')}
              </small>
            </>
          )}
        </div>
      </div>
    </section>
  )
}
