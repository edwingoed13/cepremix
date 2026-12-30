import { useLocalStorage, useMediaQuery, useOnline, watchDebounced } from '@vueuse/core'
import { onScopeDispose, ref, watch, type Ref } from 'vue'
import { usePlayerStore } from './player.store'

/** Preferencia de Ajustes: video de fondo en el reproductor. */
export const canvasOn = useLocalStorage('player:canvas', true)

const WAIT = 900 // quien pasa canciones rápido no pide nada
const POLL = 1500
const TRIES = 60 // la primera vez que alguien lo pide tarda ~20 s en prepararse
const KEEP = 6

/** AV1 pesa la mitad; los iPhone sin ese lector reciben H.264. */
const format = document.createElement('video').canPlayType('video/mp4; codecs="av01.0.04M.08"') ? 'av1' : 'h264'

const query = `v=2&f=${format}` // v: la VERSION de canvas.py, para no ver los que guardó el navegador

const ready = new Map<string, string>() // id -> blob:
const missing = new Set<string>()

/** Con ahorro de datos o conexión lenta no se descarga. */
function lightNetwork(): boolean {
  const net = (navigator as { connection?: { saveData?: boolean; effectiveType?: string } }).connection
  return !!net?.saveData || ['slow-2g', '2g', '3g'].includes(net?.effectiveType ?? '')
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
  const response = await fetch(`/canvas/${encodeURIComponent(id)}?${query}`, { signal })
  if (response.status === 202 || response.status === 503) return 'wait'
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
        await fetch(`/canvas/${encodeURIComponent(id)}?${query}&solo=1`).catch(() => undefined)
      }
    },
    { debounce: WAIT, immediate: true },
  )
}

/**
 * Trozo del videoclip de la canción actual (blob:) o null. Solo trabaja mientras existe quien lo
 * usa (el reproductor abierto), y deja preparándose en el servidor el de la siguiente.
 */
export function useCanvas(): Ref<string | null> {
  const player = usePlayerStore()
  const calm = useMediaQuery('(prefers-reduced-motion: reduce)')
  const online = useOnline()
  const src = ref<string | null>(null)
  let job: AbortController | undefined

  watch(
    () => (canvasOn.value && !calm.value && online.value ? player.current?.id : undefined),
    async (id) => {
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
  return src
}
