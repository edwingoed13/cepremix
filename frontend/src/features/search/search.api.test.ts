import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/shared/lib/api', () => ({ apiFetch: vi.fn() }))

import { apiFetch } from '@/shared/lib/api'
import { searchTracks } from './search.api'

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
