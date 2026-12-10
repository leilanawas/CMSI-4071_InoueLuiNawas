import { Link } from 'react-router-dom'

/** Photo / Live switch shared by both scanning screens. */
export function ScanModeTabs({ active }: { active: 'photo' | 'live' }) {
  const base = 'rounded-lg px-3 py-2.5 text-center text-xs font-semibold uppercase tracking-wider transition-colors'
  const on = 'bg-fresh-600 text-white'
  const off = 'text-ink-500'
  return (
    <div className="grid grid-cols-2 gap-1 rounded-xl border border-fresh-200 bg-white p-1">
      <Link to="/scan" aria-current={active === 'photo' ? 'page' : undefined} className={`${base} ${active === 'photo' ? on : off}`}>
        Photo
      </Link>
      <Link to="/live" aria-current={active === 'live' ? 'page' : undefined} className={`${base} ${active === 'live' ? on : off}`}>
        Live
      </Link>
    </div>
  )
}
