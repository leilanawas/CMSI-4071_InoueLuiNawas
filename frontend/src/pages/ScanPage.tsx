import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Camera, Check, ChevronLeft, ImagePlus, Loader2 } from 'lucide-react'
import { ScanModeTabs } from '../components/ScanModeTabs'
import { Stepper } from '../components/Stepper'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import {
  CATEGORIES,
  type AnalyzeResponse,
  type Detection,
  type ItemCategory,
  type RemovalCandidate,
} from '../lib/types'

type Step = 'capture' | 'review' | 'done'

const MAX_BYTES = 5 * 1024 * 1024

export function ScanPage() {
  const { token } = useAuth()
  const videoRef = useRef<HTMLVideoElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const [step, setStep] = useState<Step>('capture')
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [imageFile, setImageFile] = useState<File | null>(null)
  const [cameraActive, setCameraActive] = useState(false)
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null)
  const [detections, setDetections] = useState<Detection[]>([])
  const [removals, setRemovals] = useState<RemovalCandidate[]>([])
  const [addedCount, setAddedCount] = useState(0)
  const [removedCount, setRemovedCount] = useState(0)
  const streamRef = useRef<MediaStream | null>(null)

  useEffect(() => {
    return () => {
      stopCamera()
      if (previewUrl) URL.revokeObjectURL(previewUrl)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function stopCamera() {
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    setCameraActive(false)
  }

  async function startCamera() {
    setCameraError(null)
    setError(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError('Live camera is not supported in this browser. Use photo upload instead.')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' } },
        audio: false,
      })
      streamRef.current = stream
      setCameraActive(true)
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play()
      }
    } catch (err) {
      const name = err instanceof DOMException ? err.name : 'Error'
      if (name === 'NotAllowedError') {
        setCameraError('Camera permission denied. Allow access or upload a photo instead.')
      } else if (name === 'NotFoundError') {
        setCameraError('No camera found. Upload a photo instead.')
      } else {
        setCameraError('Could not open camera. Upload a photo instead.')
      }
      stopCamera()
    }
  }

  function setImageFromFile(file: File) {
    if (!file.type.startsWith('image/')) {
      setError('Please choose a JPEG, PNG, or WebP image.')
      return
    }
    if (file.size > MAX_BYTES) {
      setError('Image is too large (max 5 MB).')
      return
    }
    stopCamera()
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setPreviewUrl(URL.createObjectURL(file))
    setImageFile(file)
    setError(null)
    setStep('capture')
    setAnalysis(null)
  }

  function onFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (file) setImageFromFile(file)
  }

  async function snapFromCamera() {
    const video = videoRef.current
    const canvas = canvasRef.current
    if (!video || !canvas) return
    const w = video.videoWidth
    const h = video.videoHeight
    if (!w || !h) {
      setError('Camera is not ready yet — wait a moment and try again.')
      return
    }
    canvas.width = w
    canvas.height = h
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.drawImage(video, 0, 0, w, h)
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92))
    if (!blob) {
      setError('Could not capture frame.')
      return
    }
    const file = new File([blob], `stockd-capture-${Date.now()}.jpg`, { type: 'image/jpeg' })
    setImageFromFile(file)
  }

  async function analyze() {
    if (!token || !imageFile) return
    setAnalyzing(true)
    setError(null)
    try {
      let file = imageFile
      if (!file.type || file.type === 'application/octet-stream') {
        const lower = file.name.toLowerCase()
        const type = lower.endsWith('.png')
          ? 'image/png'
          : lower.endsWith('.webp')
            ? 'image/webp'
            : 'image/jpeg'
        file = new File([file], file.name || `capture.${type.split('/')[1]}`, { type })
      }
      if (file.type === 'image/heic' || file.type === 'image/heif') {
        throw new Error(
          'HEIC/HEIF from iPhone isn’t supported yet. Share as Most Compatible (JPEG), or retake in-app.',
        )
      }
      const result = await api.analyzeImage(token, file)
      setAnalysis(result)
      setDetections(result.detections.map((d) => ({ ...d })))
      setRemovals((result.to_remove || []).map((r) => ({ ...r, accepted: r.accepted ?? true })))
      setStep('review')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Recognition failed')
    } finally {
      setAnalyzing(false)
    }
  }

  function updateDetection(id: string, patch: Partial<Detection>) {
    setDetections((prev) => prev.map((d) => (d.id === id ? { ...d, ...patch } : d)))
  }

  function updateRemoval(itemId: string, patch: Partial<RemovalCandidate>) {
    setRemovals((prev) => prev.map((r) => (r.item_id === itemId ? { ...r, ...patch } : r)))
  }

  const addCandidates = detections.filter((d) => (d.role || 'add') === 'add')
  const matchedDetections = detections.filter((d) => d.role === 'matched')
  const acceptedAdds = addCandidates.filter((d) => d.accepted).length
  const acceptedRemovals = removals.filter((r) => r.accepted).length
  const canConfirm = acceptedAdds + acceptedRemovals > 0
  const unchangedCount = analysis?.unchanged?.length ?? matchedDetections.length
  const detectedCount = addCandidates.length + removals.length

  async function confirm() {
    if (!token || !analysis) return
    setConfirming(true)
    setError(null)
    try {
      const res = await api.confirmDetections(
        token,
        analysis.scan_session_id,
        detections,
        removals,
      )
      setAddedCount(res.added.length)
      setRemovedCount(res.removed?.length ?? 0)
      setStep('done')
      stopCamera()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Confirm failed')
    } finally {
      setConfirming(false)
    }
  }

  function reset() {
    stopCamera()
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setPreviewUrl(null)
    setImageFile(null)
    setAnalysis(null)
    setDetections([])
    setRemovals([])
    setAddedCount(0)
    setRemovedCount(0)
    setError(null)
    setStep('capture')
    if (fileRef.current) fileRef.current.value = ''
  }

  return (
    <div className="space-y-6">
      {step === 'capture' && (
        <div className="space-y-6 md:grid md:grid-cols-2 md:grid-rows-[auto_auto_1fr] md:items-start md:gap-x-14 md:gap-y-8 md:space-y-0">
          <div className="space-y-4 md:col-start-1 md:row-start-1">
            <div>
              <h1 className="page-title">Scan</h1>
              <p className="page-sub">
                Photograph an item or your open fridge. You’ll review everything before it’s saved.
              </p>
            </div>
            <ScanModeTabs active="photo" />
          </div>

          <section className="space-y-4 md:contents md:space-y-0">
            <div className="relative aspect-[4/5] overflow-hidden rounded-2xl bg-fresh-800 md:col-start-2 md:row-span-3 md:row-start-1 md:aspect-[4/3]">
              <video
                ref={videoRef}
                playsInline
                muted
                className={[
                  'absolute inset-0 h-full w-full object-cover',
                  cameraActive ? '' : 'hidden',
                ].join(' ')}
              />
              {!cameraActive && previewUrl && (
                <img
                  src={previewUrl}
                  alt="Capture preview"
                  className="absolute inset-0 h-full w-full object-cover"
                />
              )}
              {!cameraActive && !previewUrl && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 px-8 text-center text-white/70">
                  <Camera className="h-8 w-8" strokeWidth={1.5} />
                  <p className="text-sm">Center the item in the frame, or open your fridge and scan the shelf.</p>
                </div>
              )}
              <Viewfinder />
            </div>

            <canvas ref={canvasRef} className="hidden" />
            <input
              ref={fileRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              capture="environment"
              className="hidden"
              onChange={onFileChange}
            />

            <div className="space-y-4 md:col-start-1 md:row-start-2">
            {cameraError && (
              <p className="rounded-xl bg-amber-50 px-3 py-2.5 text-sm text-warn">{cameraError}</p>
            )}

            {cameraActive ? (
              <button type="button" onClick={() => void snapFromCamera()} className="btn-primary">
                Capture
              </button>
            ) : previewUrl ? (
              <button
                type="button"
                disabled={analyzing}
                onClick={() => void analyze()}
                className="btn-primary"
              >
                {analyzing ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Analyzing…
                  </>
                ) : (
                  'Analyze photo'
                )}
              </button>
            ) : (
              <button type="button" onClick={() => void startCamera()} className="btn-primary">
                <Camera className="h-4 w-4" />
                Open camera
              </button>
            )}

            {!cameraActive && (
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => fileRef.current?.click()}
                  className={previewUrl ? 'btn-secondary' : 'btn-secondary col-span-2'}
                >
                  <ImagePlus className="h-4 w-4" />
                  {previewUrl ? 'Choose another' : 'Upload a photo'}
                </button>
                {previewUrl && (
                  <button type="button" onClick={() => void startCamera()} className="btn-secondary">
                    <Camera className="h-4 w-4" />
                    Retake
                  </button>
                )}
              </div>
            )}
            </div>
          </section>
        </div>
      )}

      {step === 'review' && analysis && (
        <section className="space-y-6 lg:grid lg:grid-cols-[22rem_minmax(0,1fr)] lg:items-start lg:gap-x-14 lg:space-y-0">
          <div className="space-y-6 lg:sticky lg:top-24">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={reset}
              aria-label="Back"
              className="-ml-2 flex h-10 w-10 items-center justify-center rounded-xl text-fresh-600 hover:bg-fresh-100"
            >
              <ChevronLeft className="h-6 w-6" />
            </button>
            <div>
              <h1 className="page-title">Review scan</h1>
              <p className="text-xs text-ink-500">
                {detectedCount} {detectedCount === 1 ? 'item' : 'items'} detected
              </p>
            </div>
          </div>

          {previewUrl && (
            <div className="relative aspect-[16/10] overflow-hidden rounded-2xl bg-fresh-800">
              <img src={previewUrl} alt="Scanned" className="h-full w-full object-cover" />
              <Viewfinder inset="inset-8" />
            </div>
          )}

          {analysis.reconciliation_message && (
            <p className="text-sm text-ink-600">{analysis.reconciliation_message}</p>
          )}

          <div className="grid grid-cols-3 divide-x divide-fresh-100 rounded-2xl border border-fresh-100 bg-white">
            <Stat label="To add" value={acceptedAdds} />
            <Stat label="To remove" value={acceptedRemovals} />
            <Stat label="Unchanged" value={unchangedCount} />
          </div>
          </div>

          <div className="space-y-6">
          <ReviewSection
            title="Entering"
            empty="No new items detected — everything matched inventory or the photo was empty."
            count={addCandidates.length}
          >
            {addCandidates.map((d, i) => (
              <DetectionCard
                key={d.id}
                index={i + 1}
                total={addCandidates.length}
                detection={d}
                onChange={(patch) => updateDetection(d.id, patch)}
              />
            ))}
          </ReviewSection>

          <ReviewSection
            title="Leaving"
            empty="Nothing looks missing from inventory compared to this photo."
            count={removals.length}
          >
            {removals.map((r, i) => (
              <li
                key={r.item_id}
                className={['card space-y-4 p-4', !r.accepted ? 'opacity-60' : ''].join(' ')}
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="eyebrow">
                      Not in photo · {String(i + 1).padStart(2, '0')} / {String(removals.length).padStart(2, '0')}
                    </p>
                    <p className="mt-1 text-xl font-medium tracking-tight text-ink-900">{r.name}</p>
                    <p className="mt-0.5 text-[13px] text-ink-500">
                      {r.quantity} {r.unit} · {r.category}
                    </p>
                  </div>
                </div>
                <div>
                  <p className="eyebrow mb-2">Direction</p>
                  <div className="segmented">
                    <button
                      type="button"
                      aria-pressed={r.accepted}
                      onClick={() => updateRemoval(r.item_id, { accepted: true })}
                    >
                      Out
                    </button>
                    <button
                      type="button"
                      aria-pressed={!r.accepted}
                      onClick={() => updateRemoval(r.item_id, { accepted: false })}
                    >
                      Keep
                    </button>
                  </div>
                </div>
              </li>
            ))}
          </ReviewSection>

          <ReviewSection
            title="Still there"
            empty="No overlapping items between photo and inventory."
            count={(analysis.unchanged || []).length}
          >
            {(analysis.unchanged || []).map((u) => (
              <li key={u.item_id} className="py-3 text-sm">
                <span className="font-medium text-ink-900">{u.name}</span>
                <span className="text-ink-400"> · matched “{u.matched_label}”</span>
              </li>
            ))}
          </ReviewSection>

          <div className="space-y-3 pt-2">
            <p className="text-center text-xs text-ink-500">Nothing is saved until you confirm.</p>
            <button
              type="button"
              disabled={confirming || !canConfirm}
              onClick={() => void confirm()}
              className="btn-primary"
            >
              {confirming ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Updating…
                </>
              ) : (
                'Confirm & update inventory'
              )}
            </button>
            <button type="button" onClick={reset} className="btn-ghost w-full">
              Cancel
            </button>
          </div>
          </div>
        </section>
      )}

      {step === 'done' && (
        <section className="py-10 text-center">
          <div className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full bg-fresh-600 text-white">
            <Check className="h-7 w-7" />
          </div>
          <h1 className="page-title">Inventory updated</h1>
          <p className="mx-auto mt-2 max-w-xs text-sm text-ink-500">
            Added {addedCount} {addedCount === 1 ? 'item' : 'items'}, removed {removedCount}.
          </p>
          <div className="mx-auto mt-8 max-w-xs space-y-2">
            <Link to="/" className="btn-primary">
              View inventory
            </Link>
            <button type="button" onClick={reset} className="btn-ghost w-full">
              Scan again
            </button>
          </div>
        </section>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-danger" role="alert">
          <p className="font-medium">Couldn’t finish that scan</p>
          <p className="mt-1 whitespace-pre-wrap">{error}</p>
        </div>
      )}
    </div>
  )
}

/** Lime corner brackets laid over a camera or photo frame. */
function Viewfinder({ inset = 'inset-10' }: { inset?: string }) {
  const corner = 'absolute h-7 w-7 border-scan'
  return (
    <div aria-hidden className={`pointer-events-none absolute ${inset}`}>
      <span className={`${corner} left-0 top-0 rounded-tl-lg border-l-[3px] border-t-[3px]`} />
      <span className={`${corner} right-0 top-0 rounded-tr-lg border-r-[3px] border-t-[3px]`} />
      <span className={`${corner} bottom-0 left-0 rounded-bl-lg border-b-[3px] border-l-[3px]`} />
      <span className={`${corner} bottom-0 right-0 rounded-br-lg border-b-[3px] border-r-[3px]`} />
    </div>
  )
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="px-4 py-3">
      <p className="eyebrow">{label}</p>
      <p className="mt-1 text-2xl font-medium tracking-tight text-fresh-600">{value}</p>
    </div>
  )
}

function ReviewSection({
  title,
  empty,
  count,
  children,
}: {
  title: string
  empty: string
  count: number
  children: React.ReactNode
}) {
  return (
    <div className="space-y-3">
      <h2 className="eyebrow border-b border-fresh-100 pb-2">{title}</h2>
      {count === 0 ? (
        <p className="text-sm text-ink-500">{empty}</p>
      ) : (
        <ul className="space-y-3 [&>li:not(.card)]:border-b [&>li:not(.card)]:border-fresh-100">{children}</ul>
      )}
    </div>
  )
}

function DetectionCard({
  detection: d,
  index,
  total,
  onChange,
}: {
  detection: Detection
  index: number
  total: number
  onChange: (patch: Partial<Detection>) => void
}) {
  const pad = (n: number) => String(n).padStart(2, '0')
  return (
    <li className={['card space-y-5 p-4', !d.accepted ? 'opacity-60' : ''].join(' ')}>
      <div>
        <div className="flex items-center justify-between">
          <p className="eyebrow">Detected item</p>
          <p className="eyebrow">
            {pad(index)} / {pad(total)}
          </p>
        </div>
        <input
          value={d.name}
          disabled={!d.accepted}
          onChange={(e) => onChange({ name: e.target.value })}
          aria-label="Item name"
          className="field field-lg mt-2"
        />
        <p className="mt-2 text-xs text-ink-500">
          AI can be wrong — edit before confirming · {(d.confidence * 100).toFixed(0)}% confident
        </p>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <p className="eyebrow mb-2">Direction</p>
          <div className="segmented">
            <button type="button" aria-pressed={d.accepted} onClick={() => onChange({ accepted: true })}>
              In
            </button>
            <button type="button" aria-pressed={!d.accepted} onClick={() => onChange({ accepted: false })}>
              Skip
            </button>
          </div>
        </div>
        <div>
          <p className="eyebrow mb-2">Amount</p>
          <Stepper
            value={d.quantity}
            disabled={!d.accepted}
            onChange={(quantity) => onChange({ quantity })}
          />
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <label className="block">
          <span className="eyebrow">Unit</span>
          <input
            value={d.unit}
            disabled={!d.accepted}
            onChange={(e) => onChange({ unit: e.target.value })}
            className="field mt-1"
          />
        </label>
        <label className="block">
          <span className="eyebrow">Category</span>
          <select
            value={d.category}
            disabled={!d.accepted}
            onChange={(e) => onChange({ category: e.target.value as ItemCategory })}
            className="field mt-1 capitalize"
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
      </div>
    </li>
  )
}
