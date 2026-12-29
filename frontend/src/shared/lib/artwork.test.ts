import { describe, expect, it } from 'vitest'
import { artworkSources, sharperSources } from './artwork'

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
  it('pide la imagen al tamaño en que se ve', () => {
    const cover = 'https://yt3.googleusercontent.com/abc=w226-h226-l90-rj'
    expect(sharperSources(cover, 300)).toEqual(['https://yt3.googleusercontent.com/abc=w544-h544-l90-rj'])
    expect(sharperSources(cover, 1500)).toEqual(['https://yt3.googleusercontent.com/abc=w1200-h1200-l90-rj'])
    expect(sharperSources('https://yt3.googleusercontent.com/abc', 900)).toEqual([])
    expect(sharperSources('https://i.ytimg.com/vi/m5ntYTX3iZU/hqdefault.jpg?sqp=x', 900)[0]).toBe('https://i.ytimg.com/vi/m5ntYTX3iZU/maxresdefault.jpg')
    expect(sharperSources('https://i.ytimg.com/vi/m5ntYTX3iZU/maxresdefault.jpg', 900)).toEqual([])
    expect(sharperSources('/icon-512.png', 900)).toEqual([])
  })
})
