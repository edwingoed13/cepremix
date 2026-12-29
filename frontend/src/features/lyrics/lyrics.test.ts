import { describe, expect, it } from 'vitest'
import { activeLine, withGaps, withWords, wordProgress } from './lyrics'

describe('letras', () => {
  it('muestra las pausas largas y quita las cortas', () => {
    const lines = withGaps([
      { t: 10, text: 'a' }, { t: 12, text: '' }, { t: 13, text: 'b' }, { t: 15, text: '' }, { t: 16, text: '' }, { t: 30, text: 'c' }, { t: 33, text: '' },
    ])
    expect(lines.map((l) => (l.gap ? `·${l.t}` : l.text))).toEqual(['·0', 'a', 'b', '·15', 'c'])
    expect(withGaps([{ t: 1, text: 'a' }]).length).toBe(1)
  })
  it('encuentra la línea que suena', () => {
    const lines = [{ t: 1, text: '' }, { t: 4, text: '' }, { t: 9, text: '' }]
    expect([0, 1, 3.9, 4, 100].map((t) => activeLine(lines, t))).toEqual([-1, 0, 0, 1, 2])
    expect(activeLine([], 5)).toBe(-1)
  })
  it('reparte la línea entre sus palabras si no traen tiempo', () => {
    const own = { t: 9, text: 'x y', words: [[9, 'x '], [11, 'y']] as [number, string][] }
    const [long, short, same] = withWords([{ t: 1, text: 'hola mundo' }, { t: 8, text: 'ya  va' }, own])
    expect(long!.words).toEqual([[1, 'hola '], [1.65, 'mundo']]) // a ritmo normal, sin estirarse 7 s
    expect(short!.words!.map((w) => w[1]).join('')).toBe('ya  va')
    expect(short!.words!.every(([t]) => t >= 8 && t < 9)).toBe(true)
    expect(same).toBe(own)
  })
  it('rellena palabra por palabra', () => {
    expect(wordProgress([[1, 'a '], [2, 'b']], 1.5, 20)).toEqual([0.5, 0])
    expect(wordProgress([[1, 'a '], [2, 'b']], 3, 20)).toEqual([1, 1])
  })
})
