import { useEffect, useState } from 'react'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import { disableLockScreenPush, enableLockScreenPush } from '../lib/push'

const NOTIFY_DAY_OPTIONS = [
  { value: 0, label: 'Only on the expiry day' },
  { value: 1, label: '1 day before' },
  { value: 2, label: '2 days before' },
  { value: 3, label: '3 days before (default)' },
  { value: 5, label: '5 days before' },
  { value: 7, label: '7 days before' },
  { value: 14, label: '14 days before' },
]

export function SettingsPage() {
  const { user, logout, token } = useAuth()
  const [pushMessage, setPushMessage] = useState<string | null>(null)
  const [pushError, setPushError] = useState<string | null>(null)
  const [subscribed, setSubscribed] = useState(false)
  const [pushReady, setPushReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notifyDays, setNotifyDays] = useState(3)
  const [notifyExpired, setNotifyExpired] = useState(true)
  const [prefsMessage, setPrefsMessage] = useState<string | null>(null)

  useEffect(() => {
    if (!token) return
    void api
      .pushStatus(token)
      .then((s) => {
        setPushReady(s.push_enabled)
        setSubscribed(s.subscribed)
        setPushMessage(s.message)
      })
      .catch(() => setPushReady(false))
    void api
      .getNotificationPrefs(token)
      .then((p) => {
        setNotifyDays(p.notify_days_before)
        setNotifyExpired(p.notify_expired)
        setPrefsMessage(p.message)
      })
      .catch(() => undefined)
  }, [token])

  async function onSavePrefs(nextDays: number, nextExpired: boolean) {
    if (!token) return
    setBusy(true)
    setPushError(null)
    try {
      const p = await api.updateNotificationPrefs(token, {
        notify_days_before: nextDays,
        notify_expired: nextExpired,
      })
      setNotifyDays(p.notify_days_before)
      setNotifyExpired(p.notify_expired)
      setPrefsMessage(p.message)
    } catch (err) {
      setPushError(err instanceof Error ? err.message : 'Could not save alert timing')
    } finally {
      setBusy(false)
    }
  }

  async function onEnable() {
    if (!token) return
    setBusy(true)
    setPushError(null)
    try {
      const msg = await enableLockScreenPush(token)
      setPushMessage(msg)
      setSubscribed(true)
    } catch (err) {
      setPushError(err instanceof Error ? err.message : 'Could not enable push')
    } finally {
      setBusy(false)
    }
  }

  async function onDisable() {
    if (!token) return
    setBusy(true)
    setPushError(null)
    try {
      const msg = await disableLockScreenPush(token)
      setPushMessage(msg)
      setSubscribed(false)
    } catch (err) {
      setPushError(err instanceof Error ? err.message : 'Could not disable push')
    } finally {
      setBusy(false)
    }
  }

  async function onSendTest() {
    if (!token) return
    setBusy(true)
    setPushError(null)
    try {
      const res = await api.pushSendExpiring(token)
      setPushMessage(res.message)
    } catch (err) {
      setPushError(err instanceof Error ? err.message : 'Could not send push')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-8 md:mx-auto md:max-w-3xl">
      <div>
        <h1 className="page-title">Settings</h1>
        <p className="page-sub">Account, alerts, and installing Stockd on your phone.</p>
      </div>

      <section className="flex items-center justify-between gap-4 border-y border-fresh-100 py-4 md:rounded-2xl md:border md:bg-white md:p-6">
        <div className="min-w-0">
          <p className="eyebrow">Account</p>
          <p className="mt-1 truncate text-[17px] font-medium text-ink-900">
            {user?.display_name || 'Household'}
          </p>
          <p className="truncate text-[13px] text-ink-500">{user?.email}</p>
        </div>
        <button type="button" onClick={() => void logout()} className="btn-secondary shrink-0">
          Log out
        </button>
      </section>

      <section className="space-y-4 md:rounded-2xl md:border md:border-fresh-100 md:bg-white md:p-6">
        <h2 className="eyebrow border-b border-fresh-100 pb-2">When to get alerts</h2>
        <p className="text-sm text-ink-500">
          Choose how early Stockd reminds you. This applies to Alerts, the Use soon card, and
          lock-screen notifications.
        </p>
        <label className="block">
          <span className="eyebrow">Remind me</span>
          <select
            id="notify-days"
            className="field mt-1"
            value={notifyDays}
            disabled={busy}
            onChange={(e) => {
              const days = Number(e.target.value)
              setNotifyDays(days)
              void onSavePrefs(days, notifyExpired)
            }}
          >
            {NOTIFY_DAY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-3 text-sm text-ink-700">
          <input
            type="checkbox"
            className="h-4 w-4 rounded border-fresh-200 accent-fresh-600"
            checked={notifyExpired}
            disabled={busy}
            onChange={(e) => {
              const next = e.target.checked
              setNotifyExpired(next)
              void onSavePrefs(notifyDays, next)
            }}
          />
          Also notify for already-expired items
        </label>
        {prefsMessage && <p className="text-sm text-fresh-600">{prefsMessage}</p>}
      </section>

      <section className="space-y-4 md:rounded-2xl md:border md:border-fresh-100 md:bg-white md:p-6">
        <h2 className="eyebrow border-b border-fresh-100 pb-2">Lock-screen alerts</h2>
        <p className="text-sm text-ink-500">
          Once enabled, Stockd sends a lock-screen alert for items inside your alert window and
          checks for expiring items automatically. You’ll only get one per day for the same items.
        </p>
        <ul className="list-disc space-y-1.5 pl-5 text-sm text-ink-600">
          <li>
            <strong className="font-medium text-ink-900">iPhone:</strong> add Stockd to your Home
            Screen first (iOS 16.4+), open it from there, then enable alerts
          </li>
          <li>
            <strong className="font-medium text-ink-900">Android:</strong> Chrome or the installed
            app over HTTPS
          </li>
          <li>
            <strong className="font-medium text-ink-900">Mac:</strong> works in Chrome
          </li>
        </ul>
        <div className="flex flex-wrap gap-2">
          {!subscribed ? (
            <button
              type="button"
              disabled={busy || !pushReady}
              onClick={() => void onEnable()}
              className="btn-primary !w-auto"
            >
              Enable lock-screen alerts
            </button>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={() => void onDisable()}
              className="btn-secondary"
            >
              Disable on this device
            </button>
          )}
          <button
            type="button"
            disabled={busy || !subscribed}
            onClick={() => void onSendTest()}
            className="btn-secondary"
          >
            Send expiring alert now
          </button>
        </div>
        {pushMessage && <p className="text-sm text-fresh-600">{pushMessage}</p>}
        {pushError && <p className="text-sm text-danger">{pushError}</p>}
        {!pushReady && (
          <p className="text-sm text-warn">
            Lock-screen alerts aren’t available right now. Please try again later.
          </p>
        )}
      </section>

      <section className="space-y-4 md:rounded-2xl md:border md:border-fresh-100 md:bg-white md:p-6">
        <h2 className="eyebrow border-b border-fresh-100 pb-2">Install Stockd</h2>
        <p className="text-sm text-ink-500">
          Add Stockd to your home screen so it opens like an app. Required for iPhone lock-screen
          notifications.
        </p>
        <ul className="list-disc space-y-1.5 pl-5 text-sm text-ink-600">
          <li>
            <strong className="font-medium text-ink-900">iPhone (Safari):</strong> Share → Add to
            Home Screen
          </li>
          <li>
            <strong className="font-medium text-ink-900">Android (Chrome):</strong> Menu ⋮ → Install
            app / Add to Home screen
          </li>
        </ul>
      </section>
    </div>
  )
}
