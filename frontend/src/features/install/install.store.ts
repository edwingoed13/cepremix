import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { installGuide } from './platform'

interface InstallPromptEvent extends Event {
  prompt(): Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}
type InstallWindow = Window & { __installPrompt?: InstallPromptEvent | null }

const SNOOZE_KEY = 'install:snooze-until'
const SNOOZE_MS = 14 * 24 * 3600 * 1000

function isStandalone(): boolean {
  return (
    ['standalone', 'fullscreen', 'minimal-ui'].some((mode) => window.matchMedia(`(display-mode: ${mode})`).matches) ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true
  )
}

/** Instalar la PWA: con el diálogo del navegador si lo ofrece; si no, con instrucciones. */
export const useInstallStore = defineStore('install', () => {
  const w = window as InstallWindow
  // index.html lo guarda si llegó antes de que cargara la app
  const promptEvent = ref<InstallPromptEvent | null>(w.__installPrompt ?? null)
  const installed = ref(isStandalone())
  const guideOpen = ref(false)
  const snoozedUntil = ref(Number(localStorage.getItem(SNOOZE_KEY) || 0))
  const guide = installGuide({ ua: navigator.userAgent, touchPoints: navigator.maxTouchPoints, secure: window.isSecureContext })

  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault()
    promptEvent.value = event as InstallPromptEvent
    installed.value = false
  })
  window.addEventListener('appinstalled', () => {
    installed.value = true
    promptEvent.value = null
  })

  const canPrompt = computed(() => !!promptEvent.value)
  const shouldOffer = computed(
    () => !installed.value && Date.now() > snoozedUntil.value && (canPrompt.value || guide.possible),
  )

  function snooze(): void {
    snoozedUntil.value = Date.now() + SNOOZE_MS
    localStorage.setItem(SNOOZE_KEY, String(snoozedUntil.value))
  }
  async function install(): Promise<void> {
    const event = promptEvent.value
    if (!event) {
      guideOpen.value = true
      return
    }
    promptEvent.value = null // cada evento solo sirve una vez
    w.__installPrompt = null
    await event.prompt()
    if ((await event.userChoice).outcome === 'dismissed') snooze()
  }

  return { installed, canPrompt, shouldOffer, guide, guideOpen, install, snooze }
})
