export type ExpiryTone = 'none' | 'ok' | 'soon' | 'expired'

export interface ExpiryInfo {
  /** Whole days from today (negative = already expired). null when no date is set. */
  days: number | null
  /** Short label: "Tomorrow", "2d", "Expired" */
  label: string
  tone: ExpiryTone
}

/** Days until an ISO date (YYYY-MM-DD), measured in the user's local calendar. */
export function daysUntil(iso: string | null | undefined): number | null {
  if (!iso) return null
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  if (!y || !m || !d) return null
  const target = new Date(y, m - 1, d)
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((target.getTime() - today.getTime()) / 86_400_000)
}

export const USE_SOON_DAYS = 3

export function expiryInfo(iso: string | null | undefined): ExpiryInfo {
  const days = daysUntil(iso)
  if (days === null) return { days, label: '—', tone: 'none' }
  if (days < 0) return { days, label: 'Expired', tone: 'expired' }
  if (days === 0) return { days, label: 'Today', tone: 'soon' }
  if (days === 1) return { days, label: 'Tomorrow', tone: 'soon' }
  if (days <= USE_SOON_DAYS) return { days, label: `${days}d`, tone: 'soon' }
  return { days, label: `${days}d`, tone: 'ok' }
}
