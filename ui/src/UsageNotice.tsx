import { useState, type ReactNode } from 'react'
import { Languages, FileCheck2, DatabaseBackup, CodeXml, Cloud } from 'lucide-react'
import { api } from './common'
import { english, setLanguage, t, type Language } from './i18n'

export function UsageNotice({
  revision,
  language,
  onAccept,
  children,
}: {
  revision: string
  language: Language
  onAccept: () => void
  children: ReactNode
}) {
  const [locale, setLocale] = useState(language)
  const [checked, setChecked] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  setLanguage(locale)

  const choose = async (accept: boolean) => {
    if (pending || (accept && !checked)) return
    setPending(true)
    setError('')
    try {
      if (accept) {
        await api('acceptNotice', { revision, confirmed: checked, language: locale })
        onAccept()
      } else {
        await api('exitBeforeUse')
      }
    } catch {
      setPending(false)
      setError(
        accept
          ? t(
              '无法保存确认记录。请检查设置目录的写入权限后重试。',
              'Could not save your acknowledgement. Check write access to the settings folder and retry.',
            )
          : t('请使用窗口右上角的关闭按钮退出。', 'Please use the window close button to exit.'),
      )
    }
  }
  return (
    <div className="shell noticeScreen">
      <section className="usageNotice" aria-labelledby="noticeTitle">
        <div className="spread">
          {children}
          <button
            className="languageToggle"
            disabled={pending}
            aria-label={t('Switch to English', '切换为中文')}
            onClick={() => {
              setChecked(false)
              setError('')
              setLocale(english() ? 'zh' : 'en')
            }}
          >
            <Languages size={16} />
            {english() ? '中文' : 'EN'}
          </button>
        </div>
        <h1 id="noticeTitle">{t('使用须知与风险提示', 'Before you use DataLab')}</h1>
        <div className="noticeBody" tabIndex={0} key={locale}>
          <p>
            {t(
              'DataLab 是一款开源的 AI 驱动的探索性数据分析工具，目前处于预览阶段。',
              'DataLab is an open-source, AI-powered workbench for exploratory data analysis. This is a preview release.',
            )}
          </p>
          <p>
            <CodeXml aria-hidden />
            <strong>{t('本机运行', 'Local execution')}</strong>
            {t(
              '本软件可能在您的计算机上执行 AI 生成的 Python 脚本。尽管软件已采取相应的安全防护措施，仍无法完全排除程序错误、运行异常、数据丢失或其他风险。',
              'DataLab may run AI-generated Python scripts on your computer. Despite safeguards, errors, crashes, data loss and other risks remain possible.',
            )}
          </p>
          <p>
            <DatabaseBackup aria-hidden />
            <strong>{t('备份数据', 'Back up your data')}</strong>
            {t(
              '使用前，请备份重要数据，建议使用原始数据的副本进行分析。',
              'Back up important files before use. We recommend working with copies of your original data.',
            )}
          </p>
          <p>
            <FileCheck2 aria-hidden />
            <strong>{t('核实结果', 'Verify results')}</strong>
            {t(
              'AI 生成的代码、图表及分析结论可能存在错误，请您自行核实。',
              'AI-generated code, charts and conclusions may contain errors. Check them independently.',
            )}
          </p>
          <p>
            <Cloud aria-hidden />
            <strong>{t('第三方服务', 'Third-party services')}</strong>
            {t(
              '启用第三方模型服务后，部分分析相关信息可能会发送至您所配置的服务商，请谨慎处理敏感及保密数据。',
              'If you enable a third-party model, some analysis information may be sent to your configured provider. Handle sensitive and confidential data with care.',
            )}
          </p>
          <div className="noticeTerms">
            <strong>{t('免责声明', 'Disclaimer')}</strong>
            {t(
              '本软件按现状提供，在适用法律允许的范围内，开发者不对因使用本软件而产生的损失承担责任。法律规定不得免除的责任除外。',
              'This software is provided “as is”. To the extent permitted by applicable law, the developers are not liable for losses arising from its use. This does not exclude any liability that cannot be waived by law.',
            )}
          </div>
        </div>
        {error && <div role="alert">{error}</div>}
        <div className="noticeActions">
          <label className="checkline">
            <input
              type="checkbox"
              checked={checked}
              disabled={pending}
              onChange={(e) => setChecked(e.target.checked)}
            />
            {t('我已阅读并理解上述风险提示。', 'I have read and understood these risks.')}
          </label>
          <div className="end">
            <button className="outline" disabled={pending} onClick={() => choose(false)}>
              {t('退出软件', 'Exit DataLab')}
            </button>
            <button className="primary" disabled={!checked || pending} onClick={() => choose(true)}>
              {t('同意并继续', 'Agree and continue')}
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}
