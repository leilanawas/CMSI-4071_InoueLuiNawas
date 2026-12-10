import { Minus, Plus } from 'lucide-react'

interface Props {
  value: number
  onChange: (value: number) => void
  min?: number
  disabled?: boolean
  label?: string
}

/** − 1 + amount control. The centre is editable so fractional amounts still work. */
export function Stepper({ value, onChange, min = 0.5, disabled = false, label = 'Amount' }: Props) {
  const round = (n: number) => Math.round(n * 100) / 100
  const dec = () => onChange(Math.max(min, round(value - 1 < min ? value / 2 : value - 1)))
  const inc = () => onChange(round(value + 1))

  return (
    <div className="flex items-center rounded-xl border border-fresh-200 bg-white">
      <button
        type="button"
        aria-label={`Decrease ${label.toLowerCase()}`}
        disabled={disabled || value <= min}
        onClick={dec}
        className="flex h-11 w-11 shrink-0 items-center justify-center text-ink-600 disabled:opacity-30"
      >
        <Minus className="h-4 w-4" />
      </button>
      <input
        aria-label={label}
        type="number"
        inputMode="decimal"
        min={min}
        step="any"
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full min-w-0 bg-transparent text-center text-base font-medium text-ink-900 outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
      />
      <button
        type="button"
        aria-label={`Increase ${label.toLowerCase()}`}
        disabled={disabled}
        onClick={inc}
        className="flex h-11 w-11 shrink-0 items-center justify-center text-ink-600 disabled:opacity-30"
      >
        <Plus className="h-4 w-4" />
      </button>
    </div>
  )
}
