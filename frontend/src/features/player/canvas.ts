import { useLocalStorage, useMediaQuery, useOnline, watchDebounced } from '@vueuse/core'
import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import { usePlayerStore } from './player.store'

type Net = { saveData?: boolean; effectiveType?: string }
const net = (): Net | undefined => (navigator as { connection?: Net }).connection

/** Lo que se eligió en Ajustes: '' = nada todavía. */
const chosen = useLocalStorage<'' | 'on' | 'off'>('player:canvas-choice', localStorage.getItem('player:canvas') === 'false' ? 'off' : '')
const calm = useMediaQuery('(prefers-reduced-motion: reduce)')

/** El teléfono pide menos movimiento o ahorrar datos: empieza apagado, pero se puede encender. */
export const canvasHeld = computed(() => !chosen.value && (calm.value || !!net()?.saveData))
/** Preferencia de Ajustes: video de fondo en el reproductor. */
export const canvasOn = computed({
  get: () => (chosen.value ? chosen.value === 'on' : !canvasHeld.value),
  set: (on) => (chosen.value = on ? 'on' : 'off'),
})

const WAIT = 900 // quien pasa canciones rápido no pide nada
const POLL = 1500
const TRIES = 80 // la primera vez que alguien lo pide tarda ~30 s en prepararse
const KEEP = 6

/** AV1 pesa la mitad. H.264, para los que no lo leen (muchos iPhone), van a tirones o ya fallaron. */
const av1Failed = useLocalStorage('player:canvas-h264', false)
const av1Smooth: Promise<boolean> = (async () => {
  const contentType = 'video/mp4; codecs="av01.0.05M.08"'
  if (!document.createElement('video').canPlayType(contentType)) return false
  try {
    const video = { contentType, width: 608, height: 1080, bitrate: 600_000, framerate: 30 }
    const info = await navigator.mediaCapabilities.decodingInfo({ type: 'file', video })
    return info.supported && info.smooth
  } catch {
    return true // navegador sin esa consulta
  }
})()
const wantsAv1 = async (): Promise<boolean> => !av1Failed.value && (await av1Smooth)
/** v: la VERSION de canvas.py, para no ver los que guardó el navegador. */
const address = async (id: string): Promise<string> => `/canvas/${encodeURIComponent(id)}?v=3&f=${(await wantsAv1()) ? 'av1' : 'h264'}`

const ready = new Map<string, string>() // id -> blob:
const missing = new Set<string>()

/** Solo con señal muy mala. '3g' no cuenta: Android lo dice a menudo con buena conexión. */
function lightNetwork(): boolean {
  return ['slow-2g', '2g'].includes(net()?.effectiveType ?? '')
}

const sleep = (ms: number, signal: AbortSignal): Promise<void> =>
  new Promise((resolve, reject) => {
    const timer = window.setTimeout(resolve, ms)
    signal.addEventListener('abort', () => {
      window.clearTimeout(timer)
      reject(new DOMException('', 'AbortError'))
    }, { once: true })
  })

/** 'wait' = el servidor lo está preparando. */
async function ask(id: string, signal: AbortSignal): Promise<string | null | 'wait'> {
  const known = ready.get(id)
  if (known) return known
  if (missing.has(id)) return null
  const response = await fetch(await address(id), { signal })
  if (response.status === 202 || response.status >= 500) return 'wait'
  if (response.status !== 200 || !response.headers.get('content-type')?.startsWith('video/')) {
    missing.add(id)
    return null
  }
  const url = URL.createObjectURL(await response.blob())
  ready.set(id, url)
  return url
}

/** Suelta los más antiguos, menos el que se está viendo. */
function trim(current: string): void {
  for (const [id, url] of ready) {
    if (ready.size <= KEEP) break
    if (id === current) continue
    URL.revokeObjectURL(url)
    ready.delete(id)
  }
}

/**
 * Mientras suena música, el servidor va preparando el video de esta canción y el de la siguiente:
 * al abrir el reproductor ya suele estar. Aquí no se descarga nada.
 */
export function usePrepareCanvas(): void {
  const player = usePlayerStore()
  watchDebounced(
    () => (canvasOn.value && player.isPlaying ? [player.current?.id, player.isRemote ? undefined : player.upNext[0]?.id].join() : ''),
    async (ids) => {
      if (!ids || lightNetwork()) return
      for (const id of ids.split(',')) {
        if (!/^[\w-]{11}$/.test(id) || ready.has(id) || missing.has(id)) continue
        await fetch(`${await address(id)}&solo=1`).catch(() => undefined)
      }
    },
    { debounce: WAIT, immediate: true },
  )
}

/**
 * Trozo del videoclip de la canción actual (blob:) o null. Solo trabaja mientras existe quien lo
 * usa (el reproductor abierto), y deja preparándose en el servidor el de la siguiente.
 */
export function useCanvas(): { src: Ref<string | null>; failed: () => Promise<void> } {
  const player = usePlayerStore()
  const online = useOnline()
  const src = ref<string | null>(null)
  const retry = ref(0)
  let job: AbortController | undefined

  watch(
    [() => (canvasOn.value && online.value ? player.current?.id : undefined), retry] as const,
    async ([id]) => {
      job?.abort()
      src.value = (id && ready.get(id)) || null
      if (!id || !/^[\w-]{11}$/.test(id) || lightNetwork()) return
      const { signal } = (job = new AbortController())
      try {
        await sleep(WAIT, signal)
        for (let i = 0; i < TRIES && !src.value; i += 1) {
          const got = await ask(id, signal)
          if (signal.aborted || got === null) break
          if (got !== 'wait') {
            src.value = got
            trim(id)
          } else await sleep(POLL, signal)
        }
        const next = player.isRemote ? undefined : player.upNext[0]?.id
        if (!signal.aborted && next && /^[\w-]{11}$/.test(next)) await ask(next, signal)
      } catch {
        /* cambió la canción, se cerró el reproductor o no hay red: queda la carátula */
      }
    },
    { immediate: true },
  )
  onScopeDispose(() => job?.abort())

  /** El teléfono no pudo mostrarlo: se pide en H.264, y si tampoco, queda la carátula. */
  async function failed(): Promise<void> {
    const id = player.current?.id
    if (!id || !src.value) return
    if (await wantsAv1()) {
      av1Failed.value = true
      for (const url of ready.values()) URL.revokeObjectURL(url)
      ready.clear()
    } else {
      missing.add(id)
      ready.delete(id)
    }
    src.value = null
    retry.value += 1
  }
  return { src, failed }
}
