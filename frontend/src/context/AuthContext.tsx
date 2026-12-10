import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { api } from '../lib/api'
import { config } from '../lib/config'
import { supabase } from '../lib/supabase'
import type { User } from '../lib/types'

const TOKEN_KEY = 'stockd_token'

interface AuthContextValue {
  user: User | null
  token: string | null
  loading: boolean
  mockMode: boolean
  login: (email: string, password: string) => Promise<void>
  signup: (email: string, password: string, displayName?: string) => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY))
  const [loading, setLoading] = useState(true)
  const [mockMode, setMockMode] = useState(config.useMock)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const health = await api.health()
        if (!cancelled) setMockMode(health.mock_mode || config.useMock)
      } catch {
        if (!cancelled) setMockMode(config.useMock)
      }

      const stored = localStorage.getItem(TOKEN_KEY)
      if (!stored) {
        if (!cancelled) setLoading(false)
        return
      }
      try {
        const me = await api.me(stored)
        if (!cancelled) {
          setUser(me)
          setToken(stored)
        }
      } catch {
        localStorage.removeItem(TOKEN_KEY)
        if (!cancelled) {
          setUser(null)
          setToken(null)
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.login(email, password)
    localStorage.setItem(TOKEN_KEY, res.access_token)
    setToken(res.access_token)
    setUser(res.user)
    setMockMode(res.mock)
  }, [])

  const signup = useCallback(async (email: string, password: string, displayName?: string) => {
    const res = await api.signup(email, password, displayName)
    localStorage.setItem(TOKEN_KEY, res.access_token)
    setToken(res.access_token)
    setUser(res.user)
    setMockMode(res.mock)
  }, [])

  const logout = useCallback(async () => {
    if (supabase) {
      await supabase.auth.signOut()
    }
    localStorage.removeItem(TOKEN_KEY)
    setToken(null)
    setUser(null)
  }, [])

  const value = useMemo(
    () => ({ user, token, loading, mockMode, login, signup, logout }),
    [user, token, loading, mockMode, login, signup, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
