import { useCallback, useEffect, useState } from 'react'
import { formatDistanceToNow, parseISO } from 'date-fns'
import { Link } from 'react-router-dom'
import { AlertTriangle, Bell, CheckCheck, Clock, Info, Loader2, Leaf } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import type { AppNotification } from '../lib/types'

export function NotificationsPage() {
  const { token } = useAuth()
  const [items, setItems] = useState<AppNotification[]>([])
  const [unread, setUnread] = useState(0)
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    if (!token) return
    setLoading(true)
    setError(null)
    try {
      const res = await api.listNotifications(token)
      setItems(res.notifications)
      setUnread(res.unread_count)
      setMessage(res.message)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load alerts')
    } finally {
      setLoading(false)
    }
  }, [token])

  useEffect(() => {
    void load()
  }, [load])

  async function markOne(id: string) {
    if (!token) return
    setBusy(true)
    try {
      await api.markNotificationRead(token, id)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not mark as read')
    } finally {
      setBusy(false)
    }
  }

  async function markAll() {
    if (!token) return
    setBusy(true)
    try {
      const res = await api.markAllNotificationsRead(token)
      setItems(res.notifications)
      setUnread(res.unread_count)
      setMessage(res.message)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not mark all read')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6 md:mx-auto md:max-w-3xl md:space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">Alerts</h1>
          <p className="page-sub">
            {!loading && message
              ? message
              : 'Expiration reminders and recent fridge activity.'}
          </p>
        </div>
        {unread > 0 && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void markAll()}
            className="btn-secondary !px-3 !py-2 text-xs"
          >
            <CheckCheck className="h-4 w-4" />
            Mark all read
          </button>
        )}
      </div>

      {loading ? (
        <div className="flex items-center gap-2 text-sm text-ink-500">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading alerts…
        </div>
      ) : items.length === 0 ? (
        <div className="py-12 text-center">
          <Bell className="mx-auto h-8 w-8 text-fresh-600" strokeWidth={1.5} />
          <p className="mt-3 text-lg font-medium text-ink-900">You’re all caught up</p>
          <p className="mt-1.5 text-sm text-ink-500">No expiry or activity alerts right now.</p>
        </div>
      ) : (
        <ul className="divide-y divide-fresh-100 border-y border-fresh-100 md:rounded-2xl md:border md:bg-white md:px-6">
          {items.map((n) => (
            <li key={n.id}>
              <NotificationCard
                notification={n}
                busy={busy}
                onRead={() => void markOne(n.id)}
              />
            </li>
          ))}
        </ul>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}
    </div>
  )
}

function NotificationCard({
  notification: n,
  busy,
  onRead,
}: {
  notification: AppNotification
  busy: boolean
  onRead: () => void
}) {
  const Icon =
    n.kind === 'expired'
      ? AlertTriangle
      : n.kind === 'expiring'
        ? Clock
        : n.kind === 'tip'
          ? Leaf
          : Info
  const tone =
    n.kind === 'expired'
      ? 'bg-red-50 text-danger'
      : n.kind === 'expiring'
        ? 'bg-amber-50 text-warn'
        : n.kind === 'tip'
          ? 'bg-fresh-100 text-fresh-600'
          : 'bg-ink-100 text-ink-600'

  let when = ''
  try {
    when = formatDistanceToNow(parseISO(n.created_at), { addSuffix: true })
  } catch {
    when = ''
  }

  return (
    <div className={['py-4', n.read ? 'opacity-60' : ''].join(' ')}>
      <div className="flex gap-3">
        <div className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${tone}`}>
          <Icon className="h-4 w-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <p className="font-medium text-ink-900">
              {!n.read && (
                <span className="mr-2 inline-block h-2 w-2 rounded-full bg-brand-dot align-middle" />
              )}
              {n.title}
            </p>
            {when && <span className="text-xs text-ink-400">{when}</span>}
          </div>
          <p className="mt-1 text-sm text-ink-600">{n.body}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {n.href && (
              <Link
                to={n.href}
                className="rounded-lg border border-fresh-200 px-3 py-1.5 text-xs font-medium text-fresh-600 hover:bg-fresh-50"
              >
                Open
              </Link>
            )}
            {!n.read && (
              <button
                type="button"
                disabled={busy}
                onClick={onRead}
                className="rounded-lg px-3 py-1.5 text-xs font-medium text-ink-600 hover:bg-fresh-100 disabled:opacity-60"
              >
                Mark read
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
