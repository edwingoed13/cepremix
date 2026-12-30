import { describe, expect, it } from 'vitest'
import { forWhiteText, pickColor, toTint, whiteContrast } from './color'

/** Imagen de 10×10 con filas de un color cada una. */
const image = (...rows: [number, number, number][]): number[] =>
  Array.from({ length: 100 }, (_, i) => [...rows[Math.floor(i / 10) % rows.length]!, 255]).flat()
const BLACK: [number, number, number] = [0, 0, 0]
const WHITE: [number, number, number] = [255, 255, 255]
const SKIN: [number, number, number] = [200, 150, 120]

describe('color de la portada', () => {
  it('elige el color real y no el promedio con el fondo', () => {
    const c = pickColor(image(BLACK, [30, 80, 200], WHITE, WHITE), 10)
    expect(c.h).toBeGreaterThan(210)
    expect(c.h).toBeLessThan(235)
  })
  it('prefiere el color de la portada a la piel', () => {
    const c = pickColor(image(SKIN, SKIN, [20, 130, 70]), 10)
    expect(c.h).toBeGreaterThan(130)
    expect(c.h).toBeLessThan(165)
  })
  it('no parte el rojo, que está a ambos lados del 0', () => {
    const { h } = pickColor(image([200, 20, 30], [200, 30, 20], [20, 90, 140]), 10)
    expect(Math.min(h, 360 - h)).toBeLessThan(12)
  })
  it('en blanco y negro queda neutro', () => {
    expect(pickColor(image(BLACK, WHITE, [120, 120, 120]), 10).s).toBeLessThan(0.1)
    expect(toTint(pickColor(image(BLACK), 10))).toMatch(/ 8% /)
  })
  it('siempre se lee el texto blanco encima', () => {
    for (let h = 0; h < 360; h += 15)
      for (const l of [0.1, 0.5, 0.9]) expect(whiteContrast(forWhiteText({ h, s: 1, l }))).toBeGreaterThanOrEqual(4.5)
    expect(whiteContrast({ h: 0, s: 0, l: 0 })).toBeCloseTo(21)
  })
})
