import type { Track } from '@/entities/track'
import { apiFetch } from '@/shared/lib/api'
import { parseDurationLabel } from '@/shared/lib/format'

/** Forma de la respuesta de FastAPI /api/search (estilo YouTube Data API). */
interface YtSearchItem {
  id: { videoId: string }
  snippet: {
    title: string
    channelTitle?: string
    thumbnails?: { default?: { url: string }; medium?: { url: string } }
  }
  duration?: string | number
}
interface YtSearchResponse {
  items: YtSearchItem[]
}

const NON_MUSIC_CONTENT =
  /\b(?:tutorial(?:es)?|how\s+to|walkthrough|guide|guia|lesson|leccion|clase|course|curso|trailer|teaser|movie|pelicula|film|cine|documentary|documental|series|episode|episodio|capitulo|chapter|reaction|reaccion|review|critica|podcast|interview|entrevista|news|noticias|gameplay|gaming|vlog|stream|explained|explicado|making\s+of|full\s+album|album\s+completo|disco\s+completo|playlist|compilation|compilacion|remix(?:es)?|karaoke)\b/i
const MAX_SEARCH_RESULTS = 25

function isMusicResult(track: Track): boolean {
  const title = track.title.normalize('NFD').replace(/[\u0300-\u036f]/g, '')
  return !NON_MUSIC_CONTENT.test(title)
}

/* ------------------------------------------------------------------
 * Búsqueda estilo Spotify (FastAPI /api/music/*, datos de YouTube Music)
 * ------------------------------------------------------------------ */
export interface MusicAlbum {
  id: string
  title: string
  artist: string
  year: string | null
  /** "Album" | "Single" | "EP" (en inglés: se traduce con albumTypeLabel) */
  type: string
  cover: string | null
}
export interface MusicArtist {
  id: string
  name: string
  thumbnail: string | null
}
export interface MusicTrack extends Track {
  album?: string | null
}
export type MusicTop =
  | { type: 'artist'; artist: MusicArtist }
  | { type: 'album'; album: MusicAlbum }
  | { type: 'song'; track: MusicTrack }

export interface MusicSearchResult {
  source: string
  top: MusicTop | null
  songs: MusicTrack[]
  albums: MusicAlbum[]
  artists: MusicArtist[]
  videos: MusicTrack[]
  /** Videos largos (mixes, discos completos): aparte para no mezclarlos con canciones */
  mixes: MusicTrack[]
}
export interface MusicAlbumDetail extends MusicAlbum {
  tracks: MusicTrack[]
  related: MusicAlbum[]
}

export function musicSearch(q: string, scope: 'all' | 'tracks' = 'all'): Promise<MusicSearchResult> {
  return apiFetch<MusicSearchResult>(`/api/music/search?q=${encodeURIComponent(q.trim())}${scope === 'tracks' ? '&scope=tracks' : ''}`)
}

export function getAlbum(id: string): Promise<MusicAlbumDetail> {
  return apiFetch<MusicAlbumDetail>(`/api/music/album/${encodeURIComponent(id)}`)
}

const ALBUM_TYPES: Record<string, string> = { album: 'Álbum', single: 'Sencillo', ep: 'EP' }
export function albumTypeLabel(type: string | null | undefined): string {
  if (!type) return 'Álbum'
  return ALBUM_TYPES[type.toLowerCase()] ?? type
}

/**
 * Búsqueda completa: primero YouTube Music (canciones, álbumes, artistas...).
 * Si falla o no trae nada, cae a /api/search y arma un resultado solo con canciones.
 */
export async function searchAll(q: string): Promise<MusicSearchResult> {
  const term = q.trim()
  const empty: MusicSearchResult = { source: 'none', top: null, songs: [], albums: [], artists: [], videos: [], mixes: [] }
  if (!term) return empty
  try {
    const r = await musicSearch(term)
    if (r.songs.length || r.videos.length || r.albums.length || r.artists.length) return r
  } catch {
    /* sin YouTube Music: usar la búsqueda clásica */
  }
  const songs = await searchTracks(term)
  return { ...empty, source: 'youtube', songs, top: songs[0] ? { type: 'song', track: songs[0] } : null }
}

/** Búsqueda breve para la cola compartida; reutiliza la API con menos categorías. */
export async function searchRoomTracks(q: string): Promise<Track[]> {
  const term = q.trim()
  if (!term) return []
  try {
    const result = await musicSearch(term, 'tracks')
    const tracks = [...result.songs, ...result.videos]
    if (tracks.length) return [...new Map(tracks.map((track) => [track.id, track])).values()]
  } catch {
    /* si YouTube Music falla, usar la búsqueda clásica */
  }
  return searchTracks(term)
}

export async function searchTracks(q: string): Promise<Track[]> {
  const term = q.trim()
  if (!term) return []
  const data = await apiFetch<YtSearchResponse>(
    `/api/search?q=${encodeURIComponent(term)}&maxResults=50`,
  )
  return (data.items ?? [])
    .map((it) => ({
      id: it.id.videoId,
      title: it.snippet.title,
      artist: it.snippet.channelTitle || 'Desconocido',
      durationSec: parseDurationLabel(it.duration ?? 0),
      thumbnail:
        it.snippet.thumbnails?.medium?.url ??
        it.snippet.thumbnails?.default?.url ??
        `https://i.ytimg.com/vi/${it.id.videoId}/hqdefault.jpg`,
    }))
    .filter(isMusicResult)
    .slice(0, MAX_SEARCH_RESULTS)
}
