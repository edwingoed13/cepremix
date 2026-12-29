import type { Track } from '@/entities/track'

/**
 * Búsqueda en la música propia (historial, favoritos, listas y descargas). Todo ocurre en el
 * dispositivo: responde en cada tecla, sin esperar a la red.
 */
interface Entry {
  track: Track
  title: string
  all: string
}

/** Minúsculas, sin tildes ni signos y con un espacio delante de cada palabra: " mi cancion". */
export function fold(text: string): string {
  const words = text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().match(/[\p{L}\p{N}]+/gu)
  return words ? ` ${words.join(' ')}` : ''
}

/** Palabras que se escriben al buscar pero no suelen estar en el nombre. */
const FILLER = new Set(['de', 'del', 'by', 'ft', 'feat', 'con', 'cancion', 'musica', 'letra', 'lyrics', 'video', 'oficial', 'official'])

/** `sources` en orden de preferencia (lo más reciente primero). Quita repetidas. */
export function buildIndex(sources: Track[][]): Entry[] {
  const ids = new Set<string>()
  const names = new Set<string>()
  const index: Entry[] = []
  for (const list of sources) {
    for (const track of list) {
      if (ids.has(track.id)) continue
      ids.add(track.id)
      const title = fold(track.title)
      const all = title + fold(track.artist)
      if (names.has(all)) continue // la misma canción con otro id (audio y video)
      names.add(all)
      index.push({ track, title, all })
    }
  }
  return index
}

/** Cada palabra escrita debe empezar alguna palabra del título o artista. */
export function searchIndex(index: Entry[], query: string, limit = 5): Track[] {
  const phrase = fold(query)
  if (phrase.length < 3) return [] // menos de 2 letras
  const typed = phrase.trim().split(' ')
  const useful = typed.filter((word) => !FILLER.has(word))
  const words = (useful.length ? useful : typed).map((word) => ` ${word}`)
  const ranked: Track[][] = [[], [], []]
  for (const { track, title, all } of index) {
    if (!words.every((word) => all.includes(word))) continue
    const rank = title.startsWith(phrase) ? 0 : words.every((word) => title.includes(word)) ? 1 : 2
    ranked[rank]!.push(track)
  }
  return ranked.flat().slice(0, limit)
}

/** Búsquedas anteriores que empiezan igual que lo escrito. */
export function matchTerms(terms: string[], query: string, limit = 3): string[] {
  const phrase = fold(query)
  if (phrase.length < 3) return []
  return terms.filter((term) => {
    const text = fold(term)
    return text !== phrase && text.includes(phrase)
  }).slice(0, limit)
}
