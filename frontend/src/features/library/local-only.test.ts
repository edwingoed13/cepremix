import { describe, expect, it } from 'vitest'
import type { LibraryData } from './merge'
import { withLocalAudio, withoutLocalAudio } from './local-only'

const local = { id: 'local:one', title: 'Mi audio', artist: 'Yo', durationSec: 0, thumbnail: '/icon.svg' }
const online = { id: 'yt-one', title: 'En línea', artist: 'Otro', durationSec: 120, thumbnail: '' }
const library: LibraryData = {
  favorites: [local, online],
  history: [local, online],
  playlists: [{ id: 'p', name: 'Lista', tracks: [local, online], createdAt: 1 }],
}

describe('audio local y sincronización', () => {
  it('excluye los archivos locales de los datos enviados al servidor', () => {
    const sent = withoutLocalAudio(library)
    expect(sent.favorites).toEqual([online])
    expect(sent.history).toEqual([online])
    expect(sent.playlists[0]?.tracks).toEqual([online])
  })

  it('conserva el audio local después de recuperar la biblioteca del servidor', () => {
    const restored = withLocalAudio(withoutLocalAudio(library), library)
    expect(restored.favorites).toEqual([local, online])
    expect(restored.history).toEqual([local, online])
    expect(restored.playlists[0]?.tracks).toEqual([online, local])
  })
})
