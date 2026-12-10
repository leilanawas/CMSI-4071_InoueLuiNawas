import { config } from './config'
import type {
  AnalyzeResponse,
  AuthResponse,
  ConfirmResponse,
  DashboardStats,
  Detection,
  AppNotification,
  InventoryItem,
  InventoryItemInput,
  NotificationListResponse,
  RecipeDetail,
  RecipeListResponse,
  RemovalCandidate,
  User,
} from './types'

function authHeaders(token: string | null, json = true): HeadersInit {
  const headers: Record<string, string> = {}
  if (json) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`
  return headers
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  token: string | null = null,
  timeoutMs = 20_000,
): Promise<T> {
  const controller = new AbortController()
  let timedOut = false
  const timer = window.setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)
  // Allow callers to pass their own signal; abort either one.
  const external = init.signal
  if (external) {
    if (external.aborted) controller.abort()
    else external.addEventListener('abort', () => controller.abort(), { once: true })
  }
  try {
    const res = await fetch(`${config.apiBaseUrl}${path}`, {
      ...init,
      signal: controller.signal,
      headers: { ...authHeaders(token), ...(init.headers || {}) },
    })
    if (!res.ok) {
      let detail = res.statusText
      try {
        const body = await res.json()
        detail = body.detail || detail
      } catch {
        /* ignore */
      }
      throw new Error(typeof detail === 'string' ? detail : 'Request failed')
    }
    if (res.status === 204) return undefined as T
    return res.json() as Promise<T>
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      if (external?.aborted && !timedOut) throw err // tab change / unmount — ignore upstream
      throw new Error('Request timed out — API may be waking up or down. Try again in a moment.')
    }
    throw err
  } finally {
    window.clearTimeout(timer)
  }
}

export const api = {
  health: () =>
    request<{
      status: string
      mock_mode: boolean
      vision_mock: boolean
      vision_provider?: string
      app?: string
    }>('/api/health'),
  signup: (email: string, password: string, display_name?: string) =>
    request<AuthResponse>('/api/auth/signup', {
      method: 'POST',
      body: JSON.stringify({ email, password, display_name }),
    }),
  login: (email: string, password: string) =>
    request<AuthResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  me: (token: string) => request<User>('/api/auth/me', {}, token),
  dashboard: (token: string) => request<DashboardStats>('/api/dashboard', {}, token),
  listInventory: (token: string, signal?: AbortSignal) =>
    request<InventoryItem[]>('/api/inventory', { signal }, token),
  createItem: (token: string, payload: InventoryItemInput) =>
    request<InventoryItem>('/api/inventory', { method: 'POST', body: JSON.stringify(payload) }, token),
  updateItem: (token: string, id: string, payload: Partial<InventoryItemInput>) =>
    request<InventoryItem>(
      `/api/inventory/${id}`,
      { method: 'PATCH', body: JSON.stringify(payload) },
      token,
    ),
  deleteItem: (token: string, id: string) =>
    request<void>(`/api/inventory/${id}`, { method: 'DELETE' }, token),

  analyzeImage: async (token: string, file: File): Promise<AnalyzeResponse> => {
    const form = new FormData()
    form.append('file', file)
    const res = await fetch(`${config.apiBaseUrl}/api/recognition/analyze`, {
      method: 'POST',
      headers: authHeaders(token, false),
      body: form,
    })
    if (!res.ok) {
      let detail = res.statusText
      try {
        const body = await res.json()
        detail = body.detail || detail
      } catch {
        /* ignore */
      }
      throw new Error(typeof detail === 'string' ? detail : 'Recognition failed')
    }
    return res.json() as Promise<AnalyzeResponse>
  },

  confirmDetections: (
    token: string,
    scan_session_id: string,
    detections: Detection[],
    removals: RemovalCandidate[] = [],
  ) =>
    request<ConfirmResponse>(
      '/api/recognition/confirm',
      {
        method: 'POST',
        body: JSON.stringify({
          scan_session_id,
          detections: detections.map((d) => ({
            id: d.id,
            name: d.name,
            category: d.category,
            quantity: d.quantity,
            unit: d.unit,
            accepted: d.accepted,
          })),
          removals: removals.map((r) => ({
            item_id: r.item_id,
            accepted: r.accepted,
          })),
        }),
      },
      token,
    ),

  listRecipes: (token: string, signal?: AbortSignal) =>
    // OpenAI recipe generation can take well over 20s
    request<RecipeListResponse>('/api/recipes', { signal }, token, 90_000),
  getRecipe: (token: string, id: string) =>
    request<RecipeDetail>(`/api/recipes/${id}`, {}, token),

  listNotifications: (token: string) =>
    request<NotificationListResponse>('/api/notifications', {}, token),
  markNotificationRead: (token: string, id: string) =>
    request<AppNotification>(`/api/notifications/${encodeURIComponent(id)}/read`, { method: 'POST' }, token),
  markAllNotificationsRead: (token: string) =>
    request<NotificationListResponse>('/api/notifications/read-all', { method: 'POST' }, token),

  getNotificationPrefs: (token: string) =>
    request<{ notify_days_before: number; notify_expired: boolean; message: string }>(
      '/api/notifications/prefs',
      {},
      token,
    ),
  updateNotificationPrefs: (
    token: string,
    body: { notify_days_before?: number; notify_expired?: boolean },
  ) =>
    request<{ notify_days_before: number; notify_expired: boolean; message: string }>(
      '/api/notifications/prefs',
      { method: 'PUT', body: JSON.stringify(body) },
      token,
    ),

  pushStatus: (token: string) =>
    request<{ push_enabled: boolean; public_key: string | null; subscribed: boolean; message: string }>(
      '/api/notifications/push/status',
      {},
      token,
    ),
  pushSubscribe: (token: string, body: { endpoint: string; keys: { p256dh: string; auth: string } }) =>
    request<{ push_enabled: boolean; public_key: string | null; subscribed: boolean; message: string }>(
      '/api/notifications/push/subscribe',
      { method: 'POST', body: JSON.stringify(body) },
      token,
    ),
  pushUnsubscribe: (token: string) =>
    request<{ push_enabled: boolean; public_key: string | null; subscribed: boolean; message: string }>(
      '/api/notifications/push/unsubscribe',
      { method: 'POST' },
      token,
    ),
  pushSendExpiring: (token: string) =>
    request<{ sent: number; failed: number; message: string }>(
      '/api/notifications/push/send-expiring',
      { method: 'POST' },
      token,
    ),
}
