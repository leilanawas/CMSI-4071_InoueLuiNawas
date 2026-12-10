import { Link } from 'react-router-dom'

type LogoProps = {
  className?: string
  size?: 'sm' | 'md' | 'lg' | 'hero'
  /** On dark backgrounds */
  inverted?: boolean
  /** When false, render as plain text (e.g. login marketing panel). Default: link to home. */
  linkToHome?: boolean
}

const sizeClass = {
  sm: 'text-2xl',
  md: 'text-[32px]',
  lg: 'text-4xl',
  hero: 'text-6xl md:text-7xl',
} as const

/** Stockd wordmark: forest-green type with an orange period. */
export function Logo({
  className = '',
  size = 'md',
  inverted = false,
  linkToHome = true,
}: LogoProps) {
  const classes = [
    'font-brand inline-block font-bold leading-none tracking-tight',
    inverted ? 'text-white' : 'text-fresh-600',
    sizeClass[size],
    linkToHome ? 'cursor-pointer hover:opacity-90' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ')

  const wordmark = (
    <>
      Stockd<span className="text-brand-dot">.</span>
    </>
  )

  if (!linkToHome) {
    return (
      <span role="img" aria-label="Stockd" className={classes}>
        {wordmark}
      </span>
    )
  }

  return (
    <Link to="/" aria-label="Stockd home" className={classes}>
      {wordmark}
    </Link>
  )
}
