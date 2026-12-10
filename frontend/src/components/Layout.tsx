import { useEffect, useState } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { Bell, BookOpen, LogOut, Refrigerator, ScanLine, Settings } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import { Logo } from './Logo'

const tabs = [
  { to: '/', label: 'Inventory', icon: Refrigerator, match: ['/', '/inventory'] },
  { to: '/scan', label: 'Scan', icon: ScanLine, match: ['/scan', '/live'] },
  { to: '/recipes', label: 'Recipes', icon: BookOpen, match: ['/recipes'] },
]

export function Layout() {
  const { token, user, logout } = useAuth()
  const { pathname } = useLocation()
  const [unread, setUnread] = useState(0)

  useEffect(() => {
    if (!token) return
    let cancelled = false
    const load = async () => {
      try {
        const res = await api.listNotifications(token)
        if (!cancelled) setUnread(res.unread_count)
      } catch {
        /* ignore badge errors */
      }
    }
    void load()
    const id = window.setInterval(() => void load(), 60_000)
    return () => {
      cancelled = true
      window.clearInterval(id)
    }
  }, [token])

  const iconButton = (active: boolean) =>
    [
      'relative flex h-10 w-10 items-center justify-center rounded-xl transition-colors',
      active ? 'bg-fresh-100 text-fresh-600' : 'text-ink-600 hover:bg-fresh-100',
    ].join(' ')

  const bell = (
    <Link
      to="/notifications"
      aria-label={unread > 0 ? `Alerts, ${unread} unread` : 'Alerts'}
      className={iconButton(pathname === '/notifications')}
    >
      <Bell className="h-5 w-5" />
      {unread > 0 && (
        <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand-dot px-1 text-[10px] font-bold text-white">
          {unread > 9 ? '9+' : unread}
        </span>
      )}
    </Link>
  )

  const gear = (
    <Link to="/settings" aria-label="Settings" className={iconButton(pathname === '/settings')}>
      <Settings className="h-5 w-5" />
    </Link>
  )

  return (
    <div className="min-h-screen">
      {/* ── Website: top navigation bar (md and up) ─────────────────────── */}
      <header className="sticky top-0 z-40 hidden border-b border-fresh-100 bg-white/90 backdrop-blur md:block">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-10 px-8">
          <Logo size="sm" />

          <nav aria-label="Primary" className="flex items-center gap-1">
            {tabs.map(({ to, label, icon: Icon, match }) => {
              const active = match.includes(pathname)
              return (
                <Link
                  key={to}
                  to={to}
                  aria-current={active ? 'page' : undefined}
                  className={[
                    'inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-medium transition-colors',
                    active
                      ? 'bg-fresh-100 text-fresh-600'
                      : 'text-ink-600 hover:bg-fresh-50 hover:text-fresh-600',
                  ].join(' ')}
                >
                  <Icon className="h-4 w-4" strokeWidth={1.75} />
                  {label}
                </Link>
              )
            })}
          </nav>

          <div className="ml-auto flex items-center gap-1">
            {bell}
            {gear}
            <span className="mx-3 h-6 w-px bg-fresh-200" aria-hidden />
            <div className="mr-2 text-right leading-tight">
              <p className="max-w-[10rem] truncate text-sm font-medium text-ink-900">
                {user?.display_name || user?.email}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void logout()}
              aria-label="Log out"
              title="Log out"
              className="flex h-10 w-10 items-center justify-center rounded-xl text-ink-600 transition-colors hover:bg-fresh-100"
            >
              <LogOut className="h-5 w-5" />
            </button>
          </div>
        </div>
      </header>

      {/* ── Phone: simple header (below md) ─────────────────────────────── */}
      <header className="mx-auto flex w-full max-w-xl items-center justify-between px-5 pb-6 pt-[max(1.5rem,env(safe-area-inset-top))] md:hidden">
        <Logo size="md" />
        <div className="flex items-center gap-1">
          {bell}
          {gear}
        </div>
      </header>

      <main className="mx-auto w-full max-w-xl px-5 pb-32 md:max-w-6xl md:px-8 md:pb-20 md:pt-12">
        <Outlet />
      </main>

      {/* ── Phone: floating tab bar (below md) ──────────────────────────── */}
      <nav
        aria-label="Primary"
        className="fixed inset-x-0 bottom-0 z-40 px-5 pb-[max(1rem,env(safe-area-inset-bottom))] md:hidden"
      >
        <div className="mx-auto flex max-w-md gap-1 rounded-2xl bg-fresh-600 p-1.5">
          {tabs.map(({ to, label, icon: Icon, match }) => {
            const active = match.includes(pathname)
            return (
              <Link
                key={to}
                to={to}
                aria-current={active ? 'page' : undefined}
                className={[
                  'flex flex-1 flex-col items-center gap-1 rounded-xl py-2 text-[10px] font-medium transition-colors',
                  active ? 'bg-white text-fresh-600' : 'text-white/70 hover:text-white',
                ].join(' ')}
              >
                <Icon className="h-5 w-5" strokeWidth={1.75} />
                <span>{label}</span>
              </Link>
            )
          })}
        </div>
      </nav>
    </div>
  )
}
