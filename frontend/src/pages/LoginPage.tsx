import { useState } from 'react'
import { Navigate } from 'react-router-dom'
import { Logo } from '../components/Logo'
import { useAuth } from '../context/AuthContext'

const highlights = [
  { title: 'Scan what you buy', body: 'Snap a photo and Stockd adds it to your fridge.' },
  { title: 'Know what to use first', body: 'See what’s expiring before it goes to waste.' },
  { title: 'Cook from what you have', body: 'Get recipe ideas based on what’s inside.' },
]

export function LoginPage() {
  const { user, loading, login, signup } = useAuth()
  const [mode, setMode] = useState<'login' | 'signup'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (!loading && user) return <Navigate to="/" replace />

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (mode === 'login') await login(email, password)
      else await signup(email, password, displayName || undefined)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="min-h-screen md:grid md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      {/* Website: brand panel */}
      <aside className="hidden flex-col justify-between bg-fresh-600 p-14 text-white md:flex lg:p-20">
        <Logo size="lg" inverted linkToHome={false} />
        <div>
          <h2 className="max-w-md text-4xl font-semibold leading-tight tracking-tight lg:text-5xl">
            Know what’s fresh. Waste less food.
          </h2>
          <ul className="mt-10 max-w-md space-y-6">
            {highlights.map((h) => (
              <li key={h.title} className="border-l-2 border-brand-dot pl-4">
                <p className="font-medium">{h.title}</p>
                <p className="mt-0.5 text-sm text-white/70">{h.body}</p>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-white/50">© {new Date().getFullYear()} Stockd.</p>
      </aside>

      <div className="mx-auto flex min-h-screen w-full max-w-sm flex-col justify-center px-6 py-10 md:max-w-md">
        {/* Phone: wordmark + tagline */}
        <div className="mb-10 md:hidden">
          <Logo size="hero" linkToHome={false} />
          <p className="mt-4 text-base text-ink-500">
            Track what’s in the fridge before it goes to waste.
          </p>
        </div>

        {/* Website: form heading */}
        <div className="mb-8 hidden md:block">
          <h1 className="page-title">{mode === 'login' ? 'Welcome back' : 'Create your account'}</h1>
          <p className="page-sub">
            {mode === 'login'
              ? 'Log in to see what’s in your fridge.'
              : 'Start tracking what’s in your fridge.'}
          </p>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-6">
          <div className="segmented">
            {(['login', 'signup'] as const).map((m) => (
              <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}>
                {m === 'login' ? 'Log in' : 'Sign up'}
              </button>
            ))}
          </div>

          {mode === 'signup' && (
            <label className="block">
              <span className="eyebrow">Name</span>
              <input
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                autoComplete="name"
                className="field mt-1"
                placeholder="Your name"
              />
            </label>
          )}

          <label className="block">
            <span className="eyebrow">Email</span>
            <input
              required
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="field mt-1"
            />
          </label>

          <label className="block">
            <span className="eyebrow">Password</span>
            <input
              required
              type="password"
              minLength={6}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="field mt-1"
            />
          </label>

          {error && <p className="text-sm text-danger">{error}</p>}

          <button type="submit" disabled={busy || loading} className="btn-primary">
            {busy ? 'Working…' : mode === 'login' ? 'Log in' : 'Create account'}
          </button>
        </form>
      </div>
    </div>
  )
}
