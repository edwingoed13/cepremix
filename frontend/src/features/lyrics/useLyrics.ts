import { computed, watch } from 'vue'
import { refDebounced } from '@vueuse/core'
import { useQuery } from '@tanstack/vue-query'
import { apiFetch } from '@/shared/lib/api'
import type { Track } from '@/entities/track'
import { isLocalTrack } from '@/features/offline/local-audio'
import { usePlayerStore } from '@/features/player/player.store'
import type { Lyrics } from './lyrics'

const CACHE = 'cepremix-lyrics'
const MAX_SAVED = 400
const POLL_MS = 6000
const NEXT_MS = 15000 // para entonces el servidor ya suele tener su audio
const MAX_POLLS = 40 // unos 4 minutos: si no llega, se deja de decir que está en camino
const cacheKey = (id: string): string => `/letras/${id}`

/** Las sincronizadas se quedan en el dispositivo: no se vuelven a pedir y sirven sin conexión. */
async function saved(id: string): Promise<Lyrics | null> {
  if (!('caches' in window)) return null
  const hit = await (await caches.open(CACHE)).match(cacheKey(id))
  return hit ? ((await hit.json()) as Lyrics) : null
}
async function save(id: string, lyrics: Lyrics): Promise<void> {
  if (!('caches' in window)) return
  const cache = await caches.open(CACHE)
  await cache.put(cacheKey(id), new Response(JSON.stringify(lyrics)))
  const keys = await cache.keys()
  await Promise.all(keys.slice(0, Math.max(0, keys.length - MAX_SAVED)).map((key) => cache.delete(key)))
}

const polls = new Map<string, number>()

async function load(track: Track, duration: number, soon = false): Promise<Lyrics> {
  const local = await saved(track.id).catch(() => null)
  if (local) return local
  const query = new URLSearchParams({ title: track.title, artist: track.artist, duration: String(duration), video: track.id })
  if (soon) query.set('soon', '1')
  const lyrics = await apiFetch<Lyrics>(`/api/lyrics?${query}`)
  if (lyrics.aligning && !soon) {
    const count = (polls.get(track.id) ?? 0) + 1
    polls.set(track.id, count)
    if (count > MAX_POLLS) {
      polls.delete(track.id)
      return { ...lyrics, aligning: false }
    }
  }
  if (lyrics.kind === 'synced' && !lyrics.aligning) void save(track.id, lyrics).catch(() => {})
  return lyrics
}

/** `lyrics`: null si no tiene, aún se busca o no se pudo buscar. `searching`: todavía puede llegar. */
export function useLyrics() {
  const player = usePlayerStore()
  // La duración llega primero de la búsqueda y luego del reproductor: esperar a que se asiente
  const live = computed(() => `${player.current?.id ?? ''}|${Math.round(player.duration)}`)
  const wanted = refDebounced(live, 500)
  const ready = computed(() => {
    const [id, duration] = wanted.value.split('|')
    return !!player.current && id === player.current.id && Number(duration) > 0 && !isLocalTrack(id!)
  })
  const { data, isFetching } = useQuery({
    queryKey: computed(() => ['lyrics', wanted.value]),
    queryFn: () => load(player.current!, Math.round(player.duration)),
    enabled: ready,
    staleTime: Infinity,
    retry: 1,
    refetchInterval: (query) =>
      query.state.data?.aligning ? POLL_MS : false,
    networkMode: 'always', // sin red todavía puede estar guardada
  })
  // Pedir ya la de la siguiente: si hay que ponerle tiempos, estarán listos cuando suene
  const next = computed(() => (ready.value && !data.value?.aligning && data.value ? player.upNext[0] : undefined))
  watch(() => next.value?.id, () => {
    const track = next.value
    if (track && track.durationSec > 0 && !player.isRemote && !isLocalTrack(track.id) && navigator.onLine)
      window.setTimeout(() => void load(track, Math.round(track.durationSec), true).catch(() => {}), NEXT_MS)
  }, { immediate: true })
  const lyrics = computed<Lyrics | null>(() => {
    if (!ready.value || !data.value?.lines.length) return null
    return data.value
  })
  const searching = computed(
    () => !!player.current && !isLocalTrack(player.current.id) && (live.value !== wanted.value || isFetching.value),
  )
  return { lyrics, searching }
}
