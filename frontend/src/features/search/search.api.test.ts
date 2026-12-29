import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/shared/lib/api', () => ({ apiFetch: vi.fn() }))

import { apiFetch } from '@/shared/lib/api'
import { searchAll, searchRoomTracks, searchTracks } from './search.api'

const item = (id: string, title: string) => ({
  id: { videoId: id },
  snippet: { title, channelTitle: 'Artista' },
  duration: '3:24',
})

describe('searchTracks', () => {
  beforeEach(() => vi.mocked(apiFetch).mockReset())

  it('excludes tutorials, movies, and other non-song videos', async () => {
    vi.mocked(apiFetch).mockResolvedValue({
      items: [
        item('song', 'Mi canción (Official Music Video)'),
        item('remix', 'Mi canción Remix'),
        item('tutorial', 'Tutorial de guitarra para principiantes'),
        item('movie', 'Película completa en español'),
        item('reaction', 'Reacción a la canción'),
      ],
    })

    const results = await searchTracks('artista')

    expect(results.map((track) => track.id)).toEqual(['song'])
    expect(apiFetch).toHaveBeenCalledWith(expect.stringContaining('&maxResults=50'))
  })

  it('returns no results for a blank query without calling the API', async () => {
    expect(await searchTracks('   ')).toEqual([])
    expect(apiFetch).not.toHaveBeenCalled()
  })
})

describe('searchAll para las salas', () => {
  beforeEach(() => vi.mocked(apiFetch).mockReset())

  it('devuelve canciones y videos de YouTube Music', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce({
      source: 'ytmusic', top: null, songs: [{ id: 'song', title: 'Canción', artist: 'Artista', durationSec: 180, thumbnail: '' }],
      videos: [], mixes: [], albums: [], artists: [],
    })
    const result = await searchAll('artista')
    expect(result.songs[0]?.id).toBe('song')
    expect(apiFetch).toHaveBeenCalledTimes(1)
  })

  it('usa la búsqueda clásica si YouTube Music responde con error', async () => {
    vi.mocked(apiFetch).mockRejectedValueOnce(new Error('502'))
      .mockResolvedValueOnce({ items: [item('fallback', 'Mi canción')] })
    const result = await searchAll('mi canción')
    expect(result.source).toBe('youtube')
    expect(result.songs[0]?.id).toBe('fallback')
  })
})

describe('searchRoomTracks', () => {
  beforeEach(() => vi.mocked(apiFetch).mockReset())

  it('pide solo canciones y videos, sin repetidos', async () => {
    const track = { id: 'a', title: 'A', artist: 'X', durationSec: 1, thumbnail: '' }
    vi.mocked(apiFetch).mockResolvedValueOnce({ songs: [track], videos: [track, { ...track, id: 'b' }] })
    expect((await searchRoomTracks('x')).map((t) => t.id)).toEqual(['a', 'b'])
    expect(apiFetch).toHaveBeenCalledWith('/api/music/search?q=x&scope=tracks')
  })

  it('usa la búsqueda clásica si falla YouTube Music', async () => {
    vi.mocked(apiFetch).mockRejectedValueOnce(new Error('502'))
      .mockResolvedValueOnce({ items: [item('fallback', 'Mi canción')] })
    expect((await searchRoomTracks('x'))[0]?.id).toBe('fallback')
  })
})
