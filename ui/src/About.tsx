import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  ArrowUpCircle,
  CheckCircle2,
  CloudOff,
  ExternalLink,
  Loader2,
  RefreshCw,
} from 'lucide-react'
import { api } from './common'
import { t } from './i18n'

type Release = {
  version?: string
  latest?: string
  status?: 'available' | 'current' | 'unavailable'
  reason?: 'network' | 'service' | 'disabled'
}

export function useUpdates(ready: boolean) {
  const [release, setRelease] = useState<Release>({})
  const [checking, setChecking] = useState(false)
  const [online, setOnline] = useState(navigator.onLine)
  const sequence = useRef(0)

  const check = useCallback(async (options: { manual?: boolean; online?: boolean } = {}) => {
    if (!navigator.onLine) return
    const id = ++sequence.current
    setChecking(true)
    try {
      const result = await api('checkUpdates', options)
      if (sequence.current === id) setRelease(result)
    } catch {
      if (sequence.current === id)
        setRelease((prev) => ({
          version: prev.version,
          status: 'unavailable',
          reason: 'service',
        }))
    } finally {
      if (sequence.current === id) setChecking(false)
    }
  }, [])

  useEffect(() => {
    if (!ready) return
    let active = true
    // The installed version stays readable even if GitHub is unreachable.
    api('about')
      .then(({ version }) => {
        if (active) setRelease((value) => ({ ...value, version }))
      })
      .catch(() => {})
    const connected = () => {
      setOnline(true)
      void check({ online: true })
    }
    const disconnected = () => {
      ++sequence.current
      setChecking(false)
      setOnline(false)
    }
    setOnline(navigator.onLine)
    void check()
    window.addEventListener('online', connected)
    window.addEventListener('offline', disconnected)
    const timer = window.setInterval(() => void check(), 6 * 60 * 60 * 1000)
    return () => {
      active = false
      ++sequence.current
      clearInterval(timer)
      window.removeEventListener('online', connected)
      window.removeEventListener('offline', disconnected)
    }
  }, [ready, check])
  return { release, online, checking, check, available: release.status === 'available' }
}

export function About({
  updates,
  children,
}: {
  updates: ReturnType<typeof useUpdates>
  children: ReactNode
}) {
  const { release, online, checking, check, available } = updates
  const [openFailed, setOpenFailed] = useState(false)
  const disabled = release.reason === 'disabled'
  const openReleases = async () => {
    try {
      await api('openReleases')
      setOpenFailed(false)
    } catch {
      setOpenFailed(true)
    }
  }
  const status = () => {
    if (!online)
      return t(
        '当前离线，联网后将自动检查更新。',
        'Offline. Updates will be checked when you reconnect.',
      )
    if (checking) return t('正在检查更新…', 'Checking for updates…')
    if (disabled)
      return t('此环境已关闭更新检查。', 'Update checks are disabled in this environment.')
    if (available) return t('发现新版本 ', 'Update available · ') + release.latest
    if (release.status === 'current') return t('未发现新版本', 'No updates available')
    if (release.reason === 'network')
      return t('暂时无法连接 GitHub，请稍后重试。', 'Could not reach GitHub. Try again later.')
    return t(
      '暂时无法获取版本信息，请稍后重试。',
      'Release information is unavailable. Try again later.',
    )
  }
  return (
    <section className="aboutApp">
      <div className="aboutBrand">
        {children}
        <p>
          {t('当前版本 ', 'Current version ')}
          {release.version || '—'}
        </p>
      </div>
      <div className="aboutUpdates">
        <div role="status" className="aboutStatus">
          {checking ? (
            <Loader2 className="animate-spin" />
          ) : !online || release.status === 'unavailable' ? (
            <CloudOff />
          ) : available ? (
            <ArrowUpCircle />
          ) : (
            <CheckCircle2 />
          )}
          <strong>{status()}</strong>
        </div>
        <div className="aboutActions">
          <button
            className="outline"
            disabled={!online || checking || disabled}
            onClick={() => check({ manual: true })}
          >
            <RefreshCw />
            {t('检查更新', 'Check for updates')}
          </button>
          {available && (
            <button className="primary" disabled={!online} onClick={openReleases}>
              {t('查看新版本', 'View release')}
              <ExternalLink />
            </button>
          )}
        </div>
      </div>
      {openFailed && (
        <p className="warning" role="alert">
          {t('请在浏览器中打开 ', 'Open this page in your browser ')}
          https://github.com/glutamate-coder/DataLab/releases
        </p>
      )}
      <p className="muted">{t('联网自动检查', 'Checks automatically when online')}</p>
    </section>
  )
}
