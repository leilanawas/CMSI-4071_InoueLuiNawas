import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Clock, Plus, Search } from 'lucide-react'
import { InventoryForm } from '../components/InventoryForm'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import { expiryInfo, USE_SOON_DAYS, type ExpiryTone } from '../lib/expiry'
import type { InventoryItem, InventoryItemInput } from '../lib/types'

const toneText: Record<ExpiryTone, string> = {
  none: 'text-ink-300',
  ok: 'text-ink-500',
  soon: 'font-medium text-warn',
  expired: 'font-medium text-danger',
}

const chipTone: Record<ExpiryTone, string> = {
  none: 'bg-white/15 text-white',
  ok: 'bg-white/15 text-white',
  soon: 'bg-[#f1d98a] text-[#4b3500]',
  expired: 'bg-[#f2b8b0] text-[#5c1710]',
}

function formatAmount(item: InventoryItem) {
  const qty = Number.isInteger(item.quantity) ? item.quantity : Number(item.quantity.toFixed(2))
  return `${qty} ${item.unit}`
}

function formatDate(iso: string | null) {
  if (!iso) return ''
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  if (!y || !m || !d) return ''
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

/** Shared column template for the desktop table. */
const ROW_GRID = 'md:grid md:grid-cols-[minmax(0,1fr)_8rem_8rem_6.5rem] md:items-center md:gap-6'

/** Survive tab unmounts so switching back doesn’t flash “Loading your fridge…”. */
let inventoryCache: InventoryItem[] | null = null

export function InventoryPage() {
  const { token } = useAuth()
  const [items, setItems] = useState<InventoryItem[]>(() => inventoryCache ?? [])
  const [loading, setLoading] = useState(() => inventoryCache === null)
  const [error, setError] = useState<string | null>(null)
  const [showForm, setShowForm] = useState(false)
  const [editing, setEditing] = useState<InventoryItem | null>(null)
  const [query, setQuery] = useState('')

  const load = useCallback(async (signal?: AbortSignal) => {
    if (!token) {
      setLoading(false)
      return
    }
    if (inventoryCache === null) setLoading(true)
    setError(null)
    try {
      const next = await api.listInventory(token, signal)
      if (signal?.aborted) return
      inventoryCache = next
      setItems(next)
    } catch (err) {
      if (signal?.aborted) return
      setError(err instanceof Error ? err.message : 'Failed to load inventory')
      if (inventoryCache === null) setItems([])
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [token])

  useEffect(() => {
    const ac = new AbortController()
    void load(ac.signal)
    return () => ac.abort()
  }, [load])

  async function handleCreate(payload: InventoryItemInput) {
    if (!token) return
    await api.createItem(token, payload)
    setShowForm(false)
    inventoryCache = null
    await load()
  }

  async function handleUpdate(payload: InventoryItemInput) {
    if (!token || !editing) return
    await api.updateItem(token, editing.id, payload)
    setEditing(null)
    inventoryCache = null
    await load()
  }

  async function handleDelete() {
    if (!token || !editing) return
    if (!confirm(`Remove ${editing.name} from the fridge?`)) return
    await api.deleteItem(token, editing.id)
    setEditing(null)
    inventoryCache = null
    await load()
  }

  const useSoon = useMemo(
    () =>
      items
        .map((item) => ({ item, info: expiryInfo(item.expires_on) }))
        .filter(({ info }) => info.days !== null && info.days <= USE_SOON_DAYS)
        .sort((a, b) => (a.info.days ?? 0) - (b.info.days ?? 0)),
    [items],
  )

  const expiredCount = useSoon.filter(({ info }) => info.tone === 'expired').length
  const expiringCount = useSoon.length - expiredCount

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return items
    return items.filter((i) => `${i.name} ${i.category} ${i.location}`.toLowerCase().includes(q))
  }, [items, query])

  if (showForm || editing) {
    return (
      <InventoryForm
        key={editing?.id ?? 'new'}
        initial={editing}
        onSubmit={editing ? handleUpdate : handleCreate}
        onDelete={editing ? handleDelete : undefined}
        onCancel={() => {
          setShowForm(false)
          setEditing(null)
        }}
      />
    )
  }

  return (
    <div className="space-y-6 md:space-y-10">
      {/* Title + search (+ Add on desktop) */}
      <div className="flex flex-col gap-6 md:flex-row md:items-end md:justify-between md:gap-8">
        <div>
          <h1 className="page-title">Home fridge</h1>
          <p className="page-sub hidden md:block">
            {items.length} {items.length === 1 ? 'item' : 'items'}
            {useSoon.length > 0 ? ` · ${useSoon.length} to use soon` : ' · nothing expiring soon'}
          </p>
        </div>

        <div className="flex items-center gap-3 md:w-[26rem]">
          <label className="flex flex-1 items-center gap-2 rounded-xl bg-fresh-100/70 px-3.5 py-3 text-ink-500 focus-within:ring-1 focus-within:ring-fresh-600 md:border md:border-fresh-200 md:bg-white">
            <Search className="h-4 w-4 shrink-0" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search your fridge"
              aria-label="Search your fridge"
              className="w-full bg-transparent text-sm text-ink-900 outline-none placeholder:text-ink-500"
            />
          </label>
          <button
            type="button"
            onClick={() => setShowForm(true)}
            className="btn-primary hidden !w-auto shrink-0 md:inline-flex"
          >
            <Plus className="h-4 w-4" />
            Add item
          </button>
        </div>
      </div>

      <div className="space-y-6 md:grid md:grid-cols-[minmax(0,1fr)_19rem] md:items-start md:gap-10 md:space-y-0 lg:grid-cols-[minmax(0,1fr)_22rem]">
        {/* Sidebar on desktop, first on phone */}
        <aside className="space-y-6 md:order-2 md:sticky md:top-24">
          {useSoon.length > 0 && (
            <section aria-label="Use soon" className="rounded-2xl bg-fresh-600 p-4 text-white md:p-5">
              <div className="flex items-center justify-between">
                <p className="inline-flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.08em] text-white/70">
                  <Clock className="h-3.5 w-3.5" />
                  Use soon
                </p>
                <p className="text-[11px] font-medium tracking-[0.08em] text-white/70">
                  {String(useSoon.length).padStart(2, '0')}
                </p>
              </div>
              <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2.5 md:mt-4 md:flex-col md:gap-y-3">
                {useSoon.slice(0, 5).map(({ item, info }) => (
                  <li
                    key={item.id}
                    className="flex items-center gap-2 text-[15px] font-medium md:justify-between"
                  >
                    {item.name}
                    <span className={`pill ${chipTone[info.tone]}`}>{info.label}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Desktop-only summary */}
          <section aria-label="Fridge summary" className="card hidden p-5 md:block">
            <p className="eyebrow">Fridge summary</p>
            <dl className="mt-4 grid grid-cols-3 divide-x divide-fresh-100 text-center">
              <div>
                <dd className="text-3xl font-medium tracking-tight text-fresh-600">{items.length}</dd>
                <dt className="mt-1 text-xs text-ink-500">Items</dt>
              </div>
              <div>
                <dd className="text-3xl font-medium tracking-tight text-warn">{expiringCount}</dd>
                <dt className="mt-1 text-xs text-ink-500">Use soon</dt>
              </div>
              <div>
                <dd className="text-3xl font-medium tracking-tight text-danger">{expiredCount}</dd>
                <dt className="mt-1 text-xs text-ink-500">Expired</dt>
              </div>
            </dl>
            <Link to="/scan" className="btn-secondary mt-5 w-full">
              Scan new items
            </Link>
          </section>
        </aside>

        {/* Inventory list */}
        <section
          aria-label="Inventory"
          className="md:order-1 md:rounded-2xl md:border md:border-fresh-100 md:bg-white md:px-6 md:pb-2 md:pt-5"
        >
          <div className="flex items-center justify-between border-b border-fresh-100 pb-3">
            <p className="eyebrow">Inventory / {String(items.length).padStart(2, '0')}</p>
            <button
              type="button"
              onClick={() => setShowForm(true)}
              className="inline-flex items-center gap-1 text-sm font-medium text-fresh-600 md:hidden"
            >
              <Plus className="h-4 w-4" />
              Add item
            </button>
          </div>

          {/* Desktop column headings */}
          {items.length > 0 && (
            <div className={`hidden border-b border-fresh-100 py-3 ${ROW_GRID}`}>
              <p className="eyebrow">Item</p>
              <p className="eyebrow">Amount</p>
              <p className="eyebrow">Category</p>
              <p className="eyebrow text-right">Expires</p>
            </div>
          )}

          {loading && <p className="py-6 text-sm text-ink-500">Loading your fridge…</p>}
          {error && <p className="py-6 text-sm text-danger">{error}</p>}

          {!loading && !error && items.length === 0 && (
            <div className="py-12 text-center">
              <p className="text-lg font-medium text-ink-900">Your fridge is empty</p>
              <p className="mx-auto mt-1.5 max-w-xs text-sm text-ink-500">
                Add items by hand or scan what you’ve got to start tracking freshness.
              </p>
              <div className="mx-auto mt-5 flex max-w-xs gap-2">
                <button type="button" onClick={() => setShowForm(true)} className="btn-primary">
                  Add item
                </button>
                <Link to="/scan" className="btn-secondary w-full">
                  Scan
                </Link>
              </div>
            </div>
          )}

          {!loading && items.length > 0 && visible.length === 0 && (
            <p className="py-6 text-sm text-ink-500">No items match “{query}”.</p>
          )}

          <ul className="divide-y divide-fresh-100">
            {visible.map((item) => {
              const info = expiryInfo(item.expires_on)
              const showLocation = item.location && item.location.toLowerCase() !== 'fridge'
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => setEditing(item)}
                    aria-label={`Edit ${item.name}`}
                    className={`-mx-2 flex w-[calc(100%+1rem)] items-center justify-between gap-4 rounded-xl px-2 py-4 text-left transition-colors md:hover:bg-fresh-50 ${ROW_GRID}`}
                  >
                    <div className="min-w-0">
                      <p className="truncate text-[17px] font-medium leading-snug text-ink-900">
                        {item.name}
                      </p>
                      <p className="mt-0.5 truncate text-[13px] text-ink-500">
                        <span className="md:hidden">
                          {formatAmount(item)}
                          {showLocation ? ` · ${item.location}` : ''}
                        </span>
                        <span className="hidden md:inline">{showLocation ? item.location : 'Fridge'}</span>
                      </p>
                    </div>
                    <p className="hidden text-sm text-ink-700 md:block">{formatAmount(item)}</p>
                    <p className="hidden text-sm capitalize text-ink-700 md:block">{item.category}</p>
                    <div className={`shrink-0 text-sm tabular-nums md:text-right ${toneText[info.tone]}`}>
                      <p>{info.label}</p>
                      {item.expires_on && (
                        <p className="hidden text-xs font-normal text-ink-400 md:block">
                          {formatDate(item.expires_on)}
                        </p>
                      )}
                    </div>
                  </button>
                </li>
              )
            })}
          </ul>
        </section>
      </div>
    </div>
  )
}
