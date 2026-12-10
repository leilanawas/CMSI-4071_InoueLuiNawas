import { useState } from 'react'
import { ChevronLeft } from 'lucide-react'
import { CATEGORIES, type InventoryItem, type InventoryItemInput, type ItemCategory } from '../lib/types'
import { Stepper } from './Stepper'

interface Props {
  initial?: InventoryItem | null
  onSubmit: (payload: InventoryItemInput) => Promise<void>
  onDelete?: () => Promise<void>
  onCancel: () => void
}

export function InventoryForm({ initial, onSubmit, onDelete, onCancel }: Props) {
  const [name, setName] = useState(initial?.name ?? '')
  const [quantity, setQuantity] = useState(initial?.quantity ?? 1)
  const [unit, setUnit] = useState(initial?.unit ?? 'each')
  const [category, setCategory] = useState<ItemCategory>(initial?.category ?? 'other')
  const [expiresOn, setExpiresOn] = useState(initial?.expires_on ?? '')
  const [location, setLocation] = useState(initial?.location ?? 'fridge')
  const [notes, setNotes] = useState(initial?.notes ?? '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(null)
    try {
      await onSubmit({
        name: name.trim(),
        quantity: Number(quantity),
        unit: unit.trim() || 'each',
        category,
        expires_on: expiresOn || null,
        location: location.trim() || 'fridge',
        notes: notes.trim() || null,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save item')
      setSaving(false)
    }
  }

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      className="space-y-6 md:mx-auto md:max-w-2xl md:space-y-8 md:rounded-2xl md:border md:border-fresh-100 md:bg-white md:p-10"
    >
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onCancel}
          aria-label="Back"
          className="-ml-2 flex h-10 w-10 items-center justify-center rounded-xl text-fresh-600 hover:bg-fresh-100"
        >
          <ChevronLeft className="h-6 w-6" />
        </button>
        <h1 className="page-title">{initial ? 'Edit item' : 'Add item'}</h1>
      </div>

      <label className="block">
        <span className="eyebrow">Item name</span>
        <input
          required
          autoFocus={!initial}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="field field-lg mt-1"
          placeholder="Spinach"
        />
      </label>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <span className="eyebrow">Amount</span>
          <div className="mt-2">
            <Stepper value={quantity} onChange={setQuantity} />
          </div>
        </div>
        <label className="block">
          <span className="eyebrow">Unit</span>
          <input
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
            className="field mt-1"
            placeholder="bag"
          />
        </label>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <label className="block">
          <span className="eyebrow">Category</span>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as ItemCategory)}
            className="field mt-1 capitalize"
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="eyebrow">Expires</span>
          <input
            type="date"
            value={expiresOn}
            onChange={(e) => setExpiresOn(e.target.value)}
            className="field mt-1"
          />
        </label>
      </div>

      <label className="block">
        <span className="eyebrow">Location</span>
        <input
          value={location}
          onChange={(e) => setLocation(e.target.value)}
          className="field mt-1"
          placeholder="crisper"
        />
      </label>

      <label className="block">
        <span className="eyebrow">Notes</span>
        <textarea
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          rows={2}
          className="field mt-1 resize-none"
        />
      </label>

      {error && <p className="text-sm text-danger">{error}</p>}

      <div className="space-y-1">
        <button type="submit" disabled={saving} className="btn-primary">
          {saving ? 'Saving…' : initial ? 'Save changes' : 'Add to fridge'}
        </button>
        <button type="button" onClick={onCancel} className="btn-ghost w-full">
          Cancel
        </button>
        {onDelete && (
          <button
            type="button"
            onClick={() => void onDelete()}
            className="w-full py-3 text-sm font-medium text-danger"
          >
            Remove from fridge
          </button>
        )}
      </div>
    </form>
  )
}
