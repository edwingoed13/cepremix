export interface LyricLine {
  text: string
  /** Segundo en que empieza (solo en letras sincronizadas). */
  t?: number
  /** Tiempo y texto de cada palabra, si la letra los trae. */
  words?: [number, string][]
  /** Pausa instrumental: se dibujan puntos en vez de texto. */
  gap?: boolean
}
export interface Lyrics {
  kind: 'synced' | 'plain' | 'none'
  lines: LyricLine[]
  /** El servidor está escuchando la canción para ponerle tiempos. */
  aligning?: boolean
}

const MIN_GAP = 5 // segundos sin cantar para mostrar los puntos

/** Convierte las líneas vacías en pausas (o las quita, si son cortas) y añade la de la introducción. */
export function withGaps(lines: LyricLine[]): LyricLine[] {
  const out: LyricLine[] = []
  if ((lines[0]?.t ?? 0) >= MIN_GAP) out.push({ t: 0, text: '', gap: true })
  lines.forEach((line, i) => {
    if (line.text) return void out.push(line)
    const next = lines.slice(i + 1).find((l) => l.text)
    if (next && next.t! - line.t! >= MIN_GAP && !out[out.length - 1]?.gap) out.push({ t: line.t, text: '', gap: true })
  })
  return out
}

/**
 * Reparte el tiempo de cada línea entre sus palabras, según lo largas que son, cuando la letra no
 * trae esos tiempos. Ritmo medido con 886 líneas que sí los traen: error típico de 0,2 s.
 */
export function withWords(lines: LyricLine[]): LyricLine[] {
  return lines.map((line, i) => {
    if (!line.text || line.words?.length || line.t === undefined) return line
    const available = ((lines[i + 1]?.t ?? Infinity) - line.t) * 0.8
    const length = Math.max(0, Math.min(available, line.text.length * 0.1 + 0.3))
    let sung = 0
    const words = line.text.split(/(?<= )/).map((word): [number, string] => {
      const start = line.t! + (length * sung) / line.text.length
      sung += word.length
      return [start, word]
    })
    return { ...line, words }
  })
}

/** Última línea que ya empezó; -1 antes de la primera. */
export function activeLine(lines: LyricLine[], time: number): number {
  let low = 0
  let high = lines.length
  while (low < high) {
    const mid = (low + high) >> 1
    if (lines[mid]!.t! <= time) low = mid + 1
    else high = mid
  }
  return low - 1
}

/** Cuánto se ha cantado de cada palabra, de 0 a 1. `end` es cuando empieza la línea siguiente. */
export function wordProgress(words: [number, string][], time: number, end: number): number[] {
  return words.map(([start], i) => {
    // La última palabra no debe estirarse durante un silencio largo
    const stop = words[i + 1]?.[0] ?? Math.min(end, start + 0.9)
    return Math.min(1, Math.max(0, (time - start) / Math.max(0.05, stop - start)))
  })
}
