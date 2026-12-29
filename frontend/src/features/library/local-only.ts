import type { LibraryData } from './merge'
import { isLocalTrack } from '@/features/offline/local-audio'

/** El servidor sincroniza listas y metadatos, pero los archivos existen solo aquí. */
export function withoutLocalAudio(data: LibraryData): LibraryData {
  return {
    favorites: data.favorites.filter((track) => !isLocalTrack(track.id)),
    history: data.history.filter((track) => !isLocalTrack(track.id)),
    playlists: data.playlists.map((playlist) => ({
      ...playlist,
      tracks: playlist.tracks.filter((track) => !isLocalTrack(track.id)),
    })),
  }
}

/** Después de traer la biblioteca de la cuenta, conservar sus pistas locales. */
export function withLocalAudio(server: LibraryData, local: LibraryData): LibraryData {
  server = withoutLocalAudio(server)
  const localFavorites = local.favorites.filter((track) => isLocalTrack(track.id))
  const localHistory = local.history.filter((track) => isLocalTrack(track.id))
  const localPlaylists = new Map(local.playlists.map((playlist) => [playlist.id, playlist]))
  return {
    favorites: [...localFavorites, ...server.favorites],
    history: [...localHistory, ...server.history],
    playlists: server.playlists.map((playlist) => ({
      ...playlist,
      tracks: [
        ...playlist.tracks,
        ...(localPlaylists.get(playlist.id)?.tracks.filter((track) => isLocalTrack(track.id)) ?? []),
      ],
    })),
  }
}
