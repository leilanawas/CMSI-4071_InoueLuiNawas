import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  Check,
  Loader2,
  Pause,
  Play,
  Radio,
  RefreshCw,
} from 'lucide-react'
import { ScanModeTabs } from '../components/ScanModeTabs'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import type { AnalyzeResponse, Detection, RemovalCandidate } from '../lib/types'

type WatchState = 'idle' | 'watching' | 'settling' | 'analyzing'

type LogEntry = {
  id: string
  at: string
  text: string
  tone: 'info' | 'ok' | 'warn'
}

/**
 * Phone prototype for continuous fridge tracking.
 * Same analyze/confirm APIs a future Pi client will call on door-close / motion.
 * Not true per-item AR tracking — event-driven snapshots while the camera stays live.
 */
export function LiveTrackPage() {
  const { token } = useAuth()
  const videoRef = useRef<HTMLVideoElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const prevGrayRef = useRef<Float32Array | null>(null)
  const cooldownUntilRef = useRef(0)
  const runningRef = useRef(false)
  const busyRef = useRef(false)
  const loopTimerRef = useRef<number | null>(null)

  const [watchState, setWatchState] = useState<WatchState>('idle')
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [motionScore, setMotionScore] = useState(0)
  const [threshold, setThreshold] = useState(18)
  const [autoConfirm, setAutoConfirm] = useState(false)
  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null)
  const [detections, setDetections] = useState<Detection[]>([])
  const [removals, setRemovals] = useState<RemovalCandidate[]>([])
  const [confirming, setConfirming] = useState(false)
  const [log, setLog] = useState<LogEntry[]>([])
  const [lastResult, setLastResult] = useState<string | null>(null)

  const thresholdRef = useRef(threshold)
  const autoConfirmRef = useRef(autoConfirm)
  useEffect(() => {
    thresholdRef.current = threshold
  }, [threshold])
  useEffect(() => {
    autoConfirmRef.current = autoConfirm
  }, [autoConfirm])

  function pushLog(text: string, tone: LogEntry['tone'] = 'info') {
    setLog((prev) =>
      [
        {
          id: `${Date.now()}-${Math.random()}`,
          at: new Date().toLocaleTimeString(),
          text,
          tone,
        },
        ...prev,
      ].slice(0, 12),
    )
  }

  function stopStream() {
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
  }

  function stopWatching() {
    runningRef.current = false
    if (loopTimerRef.current != null) {
      window.clearTimeout(loopTimerRef.current)
      loopTimerRef.current = null
    }
    stopStream()
    prevGrayRef.current = null
    setWatchState('idle')
    setMotionScore(0)
  }

  useEffect(() => {
    return () => stopWatching()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function startWatching() {
    setCameraError(null)
    setError(null)
    setLastResult(null)
    const host = window.location.hostname
    const isLocalhost = host === 'localhost' || host === '127.0.0.1'
    const secureOk = window.isSecureContext || isLocalhost
    if (!secureOk) {
      setCameraError(
        `Camera blocked on http://${host} — browsers only allow camera on HTTPS or localhost. ` +
          'On this Mac use http://127.0.0.1:5174 (not your Wi‑Fi IP). On a phone, open the HTTPS tunnel URL.',
      )
      return
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError('Camera not supported in this browser. Use Safari/Chrome over HTTPS or localhost.')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' } },
        audio: false,
      })
      streamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play()
      }
      runningRef.current = true
      prevGrayRef.current = null
      cooldownUntilRef.current = Date.now() + 2500 // ignore startup noise
      setWatchState('watching')
      pushLog('Live watch started — prop phone facing the fridge', 'ok')
      scheduleTick(120)
    } catch (err) {
      const name = err instanceof DOMException ? err.name : 'Error'
      const detail = err instanceof Error ? err.message : String(err)
      if (name === 'NotAllowedError') {
        setCameraError('Camera permission denied. Allow access in the browser address bar and try again.')
      } else if (name === 'NotFoundError') {
        setCameraError('No camera found on this device.')
      } else if (name === 'NotReadableError') {
        setCameraError('Camera is busy (another app is using it). Close FaceTime/Zoom and retry.')
      } else {
        setCameraError(
          `Could not open camera (${name}: ${detail}). On Mac use http://127.0.0.1:5174. On phone use an HTTPS tunnel.`,
        )
      }
      stopWatching()
    }
  }

  function scheduleTick(ms: number) {
    if (loopTimerRef.current != null) window.clearTimeout(loopTimerRef.current)
    loopTimerRef.current = window.setTimeout(() => {
      void tick()
    }, ms)
  }

  function sampleGray(): { gray: Float32Array; width: number; height: number } | null {
    const video = videoRef.current
    const canvas = canvasRef.current
    if (!video || !canvas || video.videoWidth < 16) return null
    const width = 96
    const height = Math.max(54, Math.round((video.videoHeight / video.videoWidth) * width))
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    if (!ctx) return null
    ctx.drawImage(video, 0, 0, width, height)
    const { data } = ctx.getImageData(0, 0, width, height)
    const gray = new Float32Array(width * height)
    for (let i = 0, j = 0; i < data.length; i += 4, j++) {
      gray[j] = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]
    }
    return { gray, width, height }
  }

  function meanAbsDiff(a: Float32Array, b: Float32Array): number {
    const n = Math.min(a.length, b.length)
    let sum = 0
    for (let i = 0; i < n; i++) sum += Math.abs(a[i] - b[i])
    return sum / n
  }

  async function captureJpeg(): Promise<File | null> {
    const video = videoRef.current
    if (!video || !video.videoWidth) return null
    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    const ctx = canvas.getContext('2d')
    if (!ctx) return null
    ctx.drawImage(video, 0, 0)
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9))
    if (!blob) return null
    return new File([blob], `live-${Date.now()}.jpg`, { type: 'image/jpeg' })
  }

  async function runAnalyze() {
    if (!token || busyRef.current) return
    busyRef.current = true
    setWatchState('analyzing')
    setError(null)
    pushLog('Scene settled — analyzing frame…', 'info')
    try {
      const file = await captureJpeg()
      if (!file) throw new Error('Could not capture frame')
      const result = await api.analyzeImage(token, file)
      setAnalysis(result)
      setDetections(result.detections.map((d) => ({ ...d })))
      setRemovals((result.to_remove || []).map((r) => ({ ...r, accepted: r.accepted ?? true })))
      const adds = result.detections.filter((d) => (d.role || 'add') === 'add').length
      const removes = (result.to_remove || []).length
      pushLog(`Plan: +${adds} / −${removes}`, 'ok')

      if (autoConfirmRef.current && (adds > 0 || removes > 0)) {
        await applyConfirm(result, result.detections, result.to_remove || [])
      } else if (adds === 0 && removes === 0) {
        pushLog('No inventory changes detected', 'info')
      } else {
        pushLog('Review the plan below, then Confirm', 'warn')
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Analyze failed'
      setError(msg)
      pushLog(msg, 'warn')
    } finally {
      busyRef.current = false
      cooldownUntilRef.current = Date.now() + 3_500
      prevGrayRef.current = null
      if (runningRef.current) {
        setWatchState('watching')
        scheduleTick(200)
      } else {
        setWatchState('idle')
      }
    }
  }

  async function applyConfirm(
    current: AnalyzeResponse,
    dets: Detection[],
    rems: RemovalCandidate[],
  ) {
    if (!token) return
    setConfirming(true)
    try {
      const payloadDets = dets.map((d) => ({
        ...d,
        accepted: (d.role || 'add') === 'add' ? d.accepted : false,
      }))
      const res = await api.confirmDetections(token, current.scan_session_id, payloadDets, rems)
      const text = `Applied +${res.added.length} / −${res.removed?.length ?? 0}`
      setLastResult(text)
      pushLog(text, 'ok')
      setAnalysis(null)
      setDetections([])
      setRemovals([])
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Confirm failed'
      setError(msg)
      pushLog(msg, 'warn')
    } finally {
      setConfirming(false)
    }
  }

  async function tick() {
    if (!runningRef.current) return
    if (busyRef.current) {
      scheduleTick(200)
      return
    }

    const sample = sampleGray()
    if (!sample) {
      scheduleTick(150)
      return
    }

    const prev = prevGrayRef.current
    prevGrayRef.current = sample.gray
    if (!prev || prev.length !== sample.gray.length) {
      scheduleTick(150)
      return
    }

    const score = meanAbsDiff(prev, sample.gray)
    setMotionScore(score)

    const now = Date.now()
    if (now < cooldownUntilRef.current) {
      scheduleTick(150)
      return
    }

    if (score >= thresholdRef.current) {
      busyRef.current = true
      setWatchState('settling')
      pushLog(`Motion score ${score.toFixed(1)} — waiting for scene to settle…`, 'info')
      await new Promise((r) => setTimeout(r, 700))
      if (!runningRef.current) {
        busyRef.current = false
        return
      }
      const settled = sampleGray()
      if (settled) prevGrayRef.current = settled.gray
      busyRef.current = false
      await runAnalyze()
      return
    }

    setWatchState('watching')
    scheduleTick(150)
  }

  const acceptedAdds = detections.filter((d) => (d.role || 'add') === 'add' && d.accepted).length
  const acceptedRemovals = removals.filter((r) => r.accepted).length
  const statusLabel =
    watchState === 'idle'
      ? 'Stopped'
      : watchState === 'watching'
        ? 'Watching for changes'
        : watchState === 'settling'
          ? 'Settling…'
          : 'Analyzing…'

  return (
    <div className="space-y-6">
      <div className="space-y-4">
        <div>
          <h1 className="page-title">Live</h1>
          <p className="page-sub">
            Keep your camera pointed at the fridge. Stockd notices changes and proposes what went in
            or out — you confirm before anything is saved.
          </p>
        </div>
        <ScanModeTabs active="live" />
      </div>

      <div className="space-y-6 lg:grid lg:grid-cols-2 lg:items-start lg:gap-14 lg:space-y-0">
      <section className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex items-center gap-2 text-sm font-medium text-ink-800">
            <Radio
              className={[
                'h-4 w-4',
                watchState === 'watching' || watchState === 'settling'
                  ? 'text-fresh-600'
                  : 'text-ink-400',
              ].join(' ')}
            />
            {statusLabel}
            {watchState !== 'idle' && (
              <span className="font-medium text-ink-400">· score {motionScore.toFixed(1)}</span>
            )}
          </div>
          {watchState === 'idle' ? (
            <button
              type="button"
              onClick={() => void startWatching()}
              className="inline-flex items-center gap-2 rounded-xl bg-fresh-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-fresh-700"
            >
              <Play className="h-4 w-4" />
              Start live watch
            </button>
          ) : (
            <button
              type="button"
              onClick={stopWatching}
              className="inline-flex items-center gap-2 rounded-xl bg-ink-900 px-4 py-2.5 text-sm font-medium text-white"
            >
              <Pause className="h-4 w-4" />
              Stop
            </button>
          )}
        </div>

        <div className="relative aspect-[4/5] overflow-hidden rounded-2xl bg-fresh-800 md:aspect-[4/3]">
          <video
            ref={videoRef}
            playsInline
            muted
            className="absolute inset-0 h-full w-full object-cover"
          />
          <div aria-hidden className="pointer-events-none absolute inset-10">
            <span className="absolute left-0 top-0 h-7 w-7 rounded-tl-lg border-l-[3px] border-t-[3px] border-scan" />
            <span className="absolute right-0 top-0 h-7 w-7 rounded-tr-lg border-r-[3px] border-t-[3px] border-scan" />
            <span className="absolute bottom-0 left-0 h-7 w-7 rounded-bl-lg border-b-[3px] border-l-[3px] border-scan" />
            <span className="absolute bottom-0 right-0 h-7 w-7 rounded-br-lg border-b-[3px] border-r-[3px] border-scan" />
          </div>
        </div>
        <canvas ref={canvasRef} className="hidden" />

        {cameraError && (
          <p className="rounded-xl bg-amber-50 px-3 py-2.5 text-sm text-warn">{cameraError}</p>
        )}

        <label className="block">
          <span className="eyebrow">Motion sensitivity · {threshold}</span>
          <input
            type="range"
            min={8}
            max={40}
            value={threshold}
            onChange={(e) => setThreshold(Number(e.target.value))}
            className="mt-3 w-full accent-fresh-600"
          />
          <span className="mt-1 block text-xs text-ink-500">Lower is more sensitive.</span>
        </label>

        <label className="flex items-center gap-3 text-sm font-medium text-ink-700">
          <input
            type="checkbox"
            checked={autoConfirm}
            onChange={(e) => setAutoConfirm(e.target.checked)}
            className="h-4 w-4 rounded border-fresh-300 text-fresh-600 accent-fresh-600"
          />
          Auto-confirm changes (applies inventory without review)
        </label>
      </section>

      <div className="space-y-6">
      {analysis && (
        <section className="card space-y-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-medium tracking-tight text-fresh-600">Review changes</h2>
            <p className="eyebrow">Just now</p>
          </div>
          {analysis.reconciliation_message && (
            <p className="text-sm text-ink-600">{analysis.reconciliation_message}</p>
          )}
          <div className="grid gap-2 text-sm sm:grid-cols-2">
            <div className="rounded-xl bg-fresh-50 px-3 py-2.5 text-fresh-800">
              <p className="eyebrow !text-fresh-600">In</p>
              <ul className="mt-1 space-y-0.5">
                {detections
                  .filter((d) => (d.role || 'add') === 'add')
                  .map((d) => (
                    <li key={d.id}>
                      + {d.name}
                      {!d.accepted ? ' (skipped)' : ''}
                    </li>
                  ))}
                {detections.filter((d) => (d.role || 'add') === 'add').length === 0 && (
                  <li className="text-ink-400">None</li>
                )}
              </ul>
            </div>
            <div className="rounded-xl bg-red-50 px-3 py-2.5 text-danger">
              <p className="eyebrow !text-danger">Out</p>
              <ul className="mt-1 space-y-0.5">
                {removals.map((r) => (
                  <li key={r.item_id}>
                    − {r.name}
                    {!r.accepted ? ' (kept)' : ''}
                  </li>
                ))}
                {removals.length === 0 && <li className="text-ink-400">None</li>}
              </ul>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={confirming || acceptedAdds + acceptedRemovals === 0}
              onClick={() => analysis && void applyConfirm(analysis, detections, removals)}
              className="btn-primary flex-1"
            >
              {confirming ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Updating…
                </>
              ) : (
                <>
                  <Check className="h-4 w-4" />
                  Confirm (+{acceptedAdds} / −{acceptedRemovals})
                </>
              )}
            </button>
            <button
              type="button"
              onClick={() => {
                setAnalysis(null)
                setDetections([])
                setRemovals([])
              }}
              className="btn-secondary"
            >
              <RefreshCw className="h-4 w-4" />
              Dismiss
            </button>
          </div>
        </section>
      )}

      {lastResult && (
        <p className="rounded-xl bg-fresh-100 px-4 py-3 text-sm font-medium text-fresh-700">
          {lastResult}
        </p>
      )}

      <section className="space-y-2">
        <h2 className="eyebrow inline-flex w-full items-center gap-2 border-b border-fresh-100 pb-2">
          <Activity className="h-3.5 w-3.5" />
          Activity
        </h2>
        {log.length === 0 ? (
          <p className="py-2 text-sm text-ink-500">
            Start watching, then add or remove something in view of the camera.
          </p>
        ) : (
          <ul className="divide-y divide-fresh-100">
            {log.map((entry) => (
              <li
                key={entry.id}
                className={[
                  'py-3 text-sm',
                  entry.tone === 'ok'
                    ? 'text-fresh-700'
                    : entry.tone === 'warn'
                      ? 'text-warn'
                      : 'text-ink-700',
                ].join(' ')}
              >
                <span className="text-xs tabular-nums text-ink-400">{entry.at}</span>
                <span className="ml-3">{entry.text}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}
      </div>
      </div>
    </div>
  )
}
