import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import type { Track } from '@/entities/track'
import {
  deleteLocalAudio,
  downloadedBytes,
  isLocalTrack,
  listLocalTracks,
  pinTrack,
  saveTrackAudio,
  storedIds,
  trimDownloads,
} from './local-audio'

/** Tope de lo guardado automáticamente: ~250 canciones. */
const MAX_BYTES = 800 * 1024 * 1024
const ARTWORK_CACHE = 'cepremix-artwork'
const POLL_MS = 3000
const POLL_TRIES = 20
const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms))

/** El service worker sirve estas portadas sin red. Se piden con CORS para guardarlas enteras. */
async function cacheArtwork(url: string): Promise<void> {
  if (!url.startsWith('http') || !('caches' in window)) return
  const response = await fetch(url, { mode: 'cors', credentials: 'omit', referrerPolicy: 'no-referrer' })
  if (response.ok) await (await caches.open(ARTWORK_CACHE)).put(url, response)
}

async function removeArtwork(url: string | undefined): Promise<void> {
  if (url && 'caches' in window) await (await caches.open(ARTWORK_CACHE)).delete(url, { ignoreVary: true })
}

/** Pide el audio cuando el servidor ya lo tiene entero, para no guardar un trozo. */
async function fetchAudio(id: string): Promise<Blob> {
  for (let attempt = 0; attempt < POLL_TRIES; attempt += 1) {
    const ready = await fetch(`/audio/${id}/prefetch`)
    if (!ready.ok) throw new Error('El servidor no pudo preparar esta canción')
    if (((await ready.json()) as { cached?: boolean }).cached) {
      const response = await fetch(`/audio/${id}`)
      if (response.status !== 200) throw new Error('No se pudo descargar la canción')
      const blob = await response.blob()
      if (!blob.size || !blob.type.startsWith('audio/')) throw new Error('El audio recibido no es válido')
      return blob
    }
    await sleep(POLL_MS)
  }
  throw new Error('La canción es demasiado larga o tardó mucho en prepararse')
}

/** Música disponible sin conexión en este navegador. */
export const useOfflineStore = defineStore('offline', () => {
  const tracks = ref<Track[]>([])
  const usedBytes = ref(0)
  const pending = ref(new Set<string>())
  const autoSave = ref(localStorage.getItem('offline:auto') !== '0')
  const downloads = computed(() => tracks.value.filter((track) => !isLocalTrack(track.id)))
  let chain: Promise<unknown> = Promise.resolve() // una descarga a la vez: no compite con la música

  async function refresh(): Promise<void> {
    tracks.value = await listLocalTracks()
    usedBytes.value = await downloadedBytes()
  }

  function setAutoSave(enabled: boolean): void {
    autoSave.value = enabled
    localStorage.setItem('offline:auto', enabled ? '1' : '0')
  }

  /** Descarga una canción. `pinned`: la pidió el usuario, así que no se borra sola. */
  function download(track: Track, pinned = true): Promise<void> {
    if (isLocalTrack(track.id) || pending.value.has(track.id)) return Promise.resolve()
    if (storedIds.has(track.id)) return pinned ? pinTrack(track.id) : Promise.resolve()
    pending.value.add(track.id)
    const job = chain.then(async () => {
      try {
        await saveTrackAudio(track, await fetchAudio(track.id), pinned)
        await cacheArtwork(track.thumbnail).catch(() => {}) // sin portada también se puede escuchar
        await trimDownloads(MAX_BYTES, track.id)
        await refresh()
      } finally {
        pending.value.delete(track.id)
      }
    })
    chain = job.catch(() => {})
    if (pinned) void navigator.storage?.persist?.().catch(() => false)
    return job
  }

  /** Descarga una lista y devuelve cuántas canciones fallaron. */
  async function downloadAll(list: Track[]): Promise<number> {
    const results = await Promise.allSettled(list.map((track) => download(track)))
    return results.filter((result) => result.status === 'rejected').length
  }

  async function remove(id: string): Promise<void> {
    const track = tracks.value.find((item) => item.id === id)
    await deleteLocalAudio(id)
    await removeArtwork(track?.thumbnail).catch(() => {})
    await refresh()
  }

  async function clearDownloads(): Promise<void> {
    for (const track of downloads.value) await deleteLocalAudio(track.id)
    if ('caches' in window) await caches.delete(ARTWORK_CACHE)
    await refresh()
  }

  void refresh().catch(() => {})

  return {
    tracks, downloads, usedBytes, pending, autoSave,
    refresh, setAutoSave, download, downloadAll, remove, clearDownloads,
  }
})
