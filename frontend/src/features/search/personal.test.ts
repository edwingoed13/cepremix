import { describe, expect, it } from 'vitest'
import type { Track } from '@/entities/track'
import { buildIndex, fold, matchTerms, searchIndex } from './personal'

const t = (id: string, title: string, artist: string): Track => ({ id, title, artist, durationSec: 1, thumbnail: '' })
const index = buildIndex([
  [t('1', 'Listen To Your Heart', 'Roxette'), t('2', 'Un Día Sin Ti (Spending My Time)', 'Roxette'), t('3', 'Corazón Partío', 'Alejandro Sanz')],
  [t('1', 'Listen To Your Heart', 'Roxette'), t('4', 'Heart Attack', 'Demi Lovato'), t('5', 'listen to your heart', 'ROXETTE')],
])
const ids = (q: string) => searchIndex(index, q).map((x) => x.id)

describe('búsqueda en la música propia', () => {
  it('ignora tildes, mayúsculas y signos', () => {
    expect(fold('¡Corazón, Partío!')).toBe(' corazon partio')
    expect(ids('corazon parti')).toEqual(['3'])
  })
  it('quita repetidas por id y por nombre', () => expect(index).toHaveLength(4))
  it('pone primero las que empiezan por lo escrito', () => expect(ids('heart')).toEqual(['4', '1']))
  it('mezcla título y artista en cualquier orden', () => {
    expect(ids('roxette dia')).toEqual(['2'])
    expect(ids('un dia sin ti de roxette')).toEqual(['2'])
    expect(ids('roxette')).toEqual(['1', '2'])
  })
  it('no busca con una letra ni a mitad de palabra', () => {
    expect(ids('l')).toEqual([])
    expect(ids('isten')).toEqual([])
    expect(ids('  ')).toEqual([])
  })
  it('sugiere búsquedas anteriores', () => expect(matchTerms(['Roxette', 'laura pausini', 'rox'], 'rox')).toEqual(['Roxette']))
  it('es rápida con mucha música', () => {
    const big = buildIndex([Array.from({ length: 3000 }, (_, i) => t(`x${i}`, `Canción número ${i}`, `Artista ${i % 50}`))])
    const start = performance.now()
    for (let i = 0; i < 20; i += 1) searchIndex(big, 'cancion numero 29')
    expect((performance.now() - start) / 20).toBeLessThan(16) // menos de un fotograma
  })
})
