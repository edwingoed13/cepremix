import type { PendingRegistration } from './auth.store'

/**
 * El registro a medias se recuerda en el dispositivo: en el móvil, al ir a la app de correo
 * a por el código, el sistema puede cerrar esta y al volver hay que seguir donde estaba.
 */
export interface SavedPending {
  pending: string
  email: string
  resendAt: number
  expiresAt: number
  method?: 'cloudflare'
}
/** Página bajo /acceso/*: Cloudflare Access pide allí el código antes de mostrarla. */
export const ACCESS_REGISTER_PATH = '/acceso/registro'
const KEY = 'auth:pending-registration'

export function savePending(p: PendingRegistration): SavedPending {
  const saved: SavedPending = {
    pending: p.pending,
    email: p.email,
    resendAt: Date.now() + p.resend_in * 1000,
    expiresAt: Date.now() + p.expires_in * 1000,
    ...(p.method ? { method: p.method } : {}),
  }
  localStorage.setItem(KEY, JSON.stringify(saved))
  return saved
}
export function clearPending(): void {
  localStorage.removeItem(KEY)
}
export function loadPending(): SavedPending | null {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || 'null') as SavedPending | null
    if (saved && saved.expiresAt > Date.now()) return saved
  } catch {
    /* dato dañado: se descarta */
  }
  clearPending()
  return null
}
