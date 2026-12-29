import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Track } from '@/entities/track'

interface Toast {
  id: number
  message: string
}
interface PromptRequest {
  title: string
  placeholder: string
  /** text = pide un texto · confirm = solo Aceptar/Cancelar */
  kind: 'text' | 'confirm'
  inputType?: 'text' | 'password'
  message?: string
  confirmLabel?: string
  danger?: boolean
  resolve: (value: string | null) => void
}

export type TrackActionContext =
  | { kind: 'default' }
  | { kind: 'favorites' }
  | { kind: 'history' }
  | { kind: 'playlist'; playlistId: string }

/** Estado de UI global: toasts y hojas (sheets) — reemplaza alert()/prompt(). */
export const useUiStore = defineStore('ui', () => {
  const toasts = ref<Toast[]>([])
  let nextId = 1
  function toast(message: string): void {
    const id = nextId++
    toasts.value.push({ id, message })
    window.setTimeout(() => {
      toasts.value = toasts.value.filter((t) => t.id !== id)
    }, 2600)
  }

  // Prompt de texto como Promise (sustituye a window.prompt)
  const prompt = ref<PromptRequest | null>(null)
  function promptText(
    title: string,
    placeholder = '',
    opts: { inputType?: 'text' | 'password'; confirmLabel?: string } = {},
  ): Promise<string | null> {
    return new Promise((resolve) => {
      prompt.value = { title, placeholder, kind: 'text', ...opts, resolve }
    })
  }
  // Confirmación como Promise<boolean> (sustituye a window.confirm)
  function confirmAction(
    title: string,
    opts: { message?: string; confirmLabel?: string; danger?: boolean } = {},
  ): Promise<boolean> {
    return new Promise((resolve) => {
      prompt.value = {
        title,
        placeholder: '',
        kind: 'confirm',
        ...opts,
        resolve: (v) => resolve(v !== null),
      }
    })
  }
  function resolvePrompt(value: string | null): void {
    prompt.value?.resolve(value)
    prompt.value = null
  }

  // Hoja "añadir a playlist"
  const addTarget = ref<Track | null>(null)
  const addContext = ref<TrackActionContext>({ kind: 'default' })
  function openAddToPlaylist(track: Track, context: TrackActionContext = { kind: 'default' }): void {
    addTarget.value = track
    addContext.value = context
  }
  function closeAddToPlaylist(): void {
    addTarget.value = null
    addContext.value = { kind: 'default' }
  }

  return {
    toasts,
    toast,
    prompt,
    promptText,
    confirmAction,
    resolvePrompt,
    addTarget,
    addContext,
    openAddToPlaylist,
    closeAddToPlaylist,
  }
})
