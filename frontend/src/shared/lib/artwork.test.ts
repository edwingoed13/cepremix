import { describe, expect, it } from 'vitest'
import { artworkSources } from './artwork'

describe('artworkSources', () => {
  it('usa la portada original y luego dos respaldos', () => {
    expect(artworkSources('https://yt3.googleusercontent.com/cover', 'm5ntYTX3iZU')).toEqual([
      'https://yt3.googleusercontent.com/cover',
      'https://i.ytimg.com/vi/m5ntYTX3iZU/mqdefault.jpg',
      '/artwork-placeholder.svg',
    ])
  })

  it('usa la imagen local cuando no hay portada ni ID de video', () => {
    expect(artworkSources('', 'invalid')).toEqual(['/artwork-placeholder.svg'])
  })
})
