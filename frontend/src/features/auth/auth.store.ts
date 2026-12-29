import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { apiFetch, ApiError, TOKEN_KEY } from '@/shared/lib/api'
import { anonymousId } from '@/shared/lib/identity'

export interface User {
  id: string
  username: string
  display_name: string
  avatar_style?: string
}
interface AuthResponse {
  token: string
  user: User
}
/** Registro a la espera del código que se envió al correo. */
export interface PendingRegistration {
  pending: string
  email: string
  resend_in: number
  /** 'cloudflare': el código lo pide Cloudflare Access en su propia página. */
  method?: 'cloudflare'
  expires_in: number
}

/**
 * Sesión requerida para entrar a la app. La cuenta sincroniza playlists, favoritos e
 * historial con el servidor y muestra el nombre del usuario en las salas.
 */
const USER_KEY = 'auth:user'

function storedUser(): User | null {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null') as User | null
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(localStorage.getItem(TOKEN_KEY))
  // Optimista: con token guardado arrancamos ya con el usuario conocido (sin parpadeo de
  // la biblioteca anónima y funcionando sin conexión); init() lo valida con el servidor.
  const user = ref<User | null>(token.value ? storedUser() : null)
  /** true cuando ya sabemos si hay sesión (evita parpadeos al arrancar). */
  const ready = ref(!token.value)

  const isLoggedIn = computed(() => !!user.value)
  /** Identidad efectiva: la cuenta si hay sesión; si no, la anónima del dispositivo. */
  const uid = computed(() => user.value?.id ?? anonymousId)
  const displayName = computed(() => user.value?.display_name ?? 'Oyente anónimo')

  function setSession(res: AuthResponse): void {
    token.value = res.token
    user.value = res.user
    localStorage.setItem(TOKEN_KEY, res.token)
    localStorage.setItem(USER_KEY, JSON.stringify(res.user))
  }
  function clearSession(): void {
    token.value = null
    user.value = null
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  }

  /** Al arrancar: validar el token guardado. */
  async function init(): Promise<void> {
    if (!token.value) {
      ready.value = true
      return
    }
    try {
      const res = await apiFetch<{ user: User }>('/api/auth/me')
      user.value = res.user
      localStorage.setItem(USER_KEY, JSON.stringify(res.user))
    } catch (e) {
      // Solo cerrar sesión si el servidor dice que el token no vale (no por estar offline)
      if (e instanceof ApiError && e.status === 401) clearSession()
    } finally {
      ready.value = true
    }
  }

  async function login(username: string, password: string): Promise<void> {
    setSession(
      await apiFetch<AuthResponse>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      }),
    )
  }

  /** `credential`: ID token que entrega el botón de Google; lo valida el servidor. */
  async function loginWithGoogle(credential: string, code = ''): Promise<void> {
    setSession(
      await apiFetch<AuthResponse>('/api/auth/google', {
        method: 'POST',
        body: JSON.stringify({ credential, code }),
      }),
    )
  }

  /** Devuelve el registro pendiente si hay que confirmar el correo; null si ya se entró. */
  async function register(p: {
    username: string
    email: string
    password: string
    display_name?: string
    code?: string
  }): Promise<PendingRegistration | null> {
    const res = await apiFetch<AuthResponse | PendingRegistration>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(p),
    })
    if ('pending' in res) return res
    setSession(res)
    return null
  }

  async function verifyRegistration(pending: string, code: string): Promise<void> {
    setSession(
      await apiFetch<AuthResponse>('/api/auth/register/verify', {
        method: 'POST',
        body: JSON.stringify({ pending, code }),
      }),
    )
  }

  /** Al volver de Cloudflare Access: crea la cuenta con el correo que ya comprobó. */
  async function confirmWithAccess(pending: string): Promise<void> {
    const init = { method: 'POST', redirect: 'manual', body: JSON.stringify({ pending }) } as const
    try {
      setSession(await apiFetch<AuthResponse>('/acceso/api/register', init))
    } catch (e) {
      // Si Access protege solo la página, esa ruta redirige (status 0) o no trae la identidad
      const reason = e instanceof ApiError ? (e.body as { reason?: string } | null)?.reason : undefined
      if (!(e instanceof ApiError) || (e.status !== 0 && reason !== 'access_required')) throw e
      setSession(await apiFetch<AuthResponse>('/api/auth/register/access', init))
    }
  }

  function resendCode(pending: string): Promise<PendingRegistration> {
    return apiFetch<PendingRegistration>('/api/auth/register/resend', {
      method: 'POST',
      body: JSON.stringify({ pending }),
    })
  }

  async function updateProfile(display_name: string, avatar_style: string): Promise<void> {
    const res = await apiFetch<{ user: User }>('/api/me/profile', {
      method: 'PATCH',
      body: JSON.stringify({ display_name, avatar_style }),
    })
    user.value = res.user
    localStorage.setItem(USER_KEY, JSON.stringify(res.user))
  }

  async function logout(): Promise<void> {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' })
    } catch {
      /* aunque falle la red, cerramos la sesión local */
    }
    clearSession()
  }

  return { user, token, ready, isLoggedIn, uid, displayName, init, login, loginWithGoogle, register, verifyRegistration, confirmWithAccess, resendCode, updateProfile, logout }
})
