import { api } from './api'

function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4)
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(base64)
  const arr = new Uint8Array(raw.length)
  for (let i = 0; i < raw.length; i++) arr[i] = raw.charCodeAt(i)
  return arr
}

export async function enableLockScreenPush(token: string): Promise<string> {
  if (!('Notification' in window) || !('serviceWorker' in navigator) || !('PushManager' in window)) {
    throw new Error(
      'This browser does not support web push. On iPhone: install to Home Screen (iOS 16.4+) and use Safari.',
    )
  }
  if (!window.isSecureContext && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1') {
    throw new Error('Lock-screen alerts need HTTPS (use your Cloudflare tunnel URL).')
  }

  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    throw new Error('Notification permission denied. Allow notifications for Stockd and try again.')
  }

  const reg = await navigator.serviceWorker.ready
  const status = await api.pushStatus(token)
  if (!status.push_enabled || !status.public_key) {
    throw new Error(status.message || 'Push is not configured on the server.')
  }

  const sub = await reg.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: urlBase64ToUint8Array(status.public_key) as BufferSource,
  })
  const json = sub.toJSON()
  if (!json.endpoint || !json.keys?.p256dh || !json.keys?.auth) {
    throw new Error('Could not create a push subscription.')
  }
  await api.pushSubscribe(token, {
    endpoint: json.endpoint,
    keys: { p256dh: json.keys.p256dh, auth: json.keys.auth },
  })
  return 'Lock-screen alerts enabled. Tap “Send expiring alert” to test.'
}

export async function disableLockScreenPush(token: string): Promise<string> {
  const reg = await navigator.serviceWorker.ready
  const sub = await reg.pushManager.getSubscription()
  if (sub) await sub.unsubscribe()
  await api.pushUnsubscribe(token)
  return 'Lock-screen alerts disabled on this device.'
}
