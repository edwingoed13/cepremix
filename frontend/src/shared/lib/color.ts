import { ref, watch, type Ref } from 'vue'

/** Tono 0-360; saturación y luminosidad 0-1. */
export interface Hsl {
  h: number
  s: number
  l: number
}

const BINS = 24
const SIZE = 32

function toHsl(r: number, g: number, b: number): Hsl {
  const max = Math.max(r, g, b)
  const d = max - Math.min(r, g, b)
  const l = max - d / 2
  if (d === 0) return { h: 0, s: 0, l }
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return { h: (h * 60 + 360) % 360, s: d / (1 - Math.abs(2 * l - 1)), l }
}

/**
 * Color que mejor representa una portada (RGBA de `size`×`size`): agrupa los píxeles por tono y
 * elige el grupo con más color. Promediar toda la imagen da siempre un marrón apagado.
 * Cuenta más la mitad de abajo, donde se funde el degradado, y menos la piel, que sale en casi
 * todas las fotos de artistas. En blanco y negro devuelve un gris azulado.
 */
export function pickColor(data: ArrayLike<number>, size: number): Hsl {
  const bins = Array.from({ length: BINS }, () => ({ w: 0, r: 0, g: 0, b: 0 }))
  let light = 0
  let seen = 0
  for (let i = 0; i < size * size; i += 1) {
    if (data[i * 4 + 3]! < 128) continue
    const r = data[i * 4]! / 255
    const g = data[i * 4 + 1]! / 255
    const b = data[i * 4 + 2]! / 255
    const { h, s, l } = toHsl(r, g, b)
    light += l
    seen += 1
    if (l < 0.07 || l > 0.96) continue // bandas negras y fondos blancos
    const chroma = Math.max(r, g, b) - Math.min(r, g, b)
    if (chroma < 0.06) continue
    const skin = h >= 8 && h <= 45 && s < 0.65 ? 0.45 : 1
    const w = chroma * skin * (i >= (size * size) / 2 ? 1.4 : 1)
    const bin = bins[Math.floor((h / 360) * BINS) % BINS]!
    bin.w += w
    bin.r += r * w
    bin.g += g * w
    bin.b += b * w
  }
  // Un tono puede caer entre dos grupos: se puntúa junto con sus vecinos
  const near = (i: number) => [bins[(i + BINS - 1) % BINS]!, bins[i]!, bins[(i + 1) % BINS]!]
  let best = 0
  let score = -1
  for (let i = 0; i < BINS; i += 1) {
    const [a, b, c] = near(i)
    const total = b!.w + (a!.w + c!.w) * 0.5
    if (total > score) [best, score] = [i, total]
  }
  if (!seen || score / seen < 0.012) return { h: 210, s: 0.08, l: seen ? light / seen : 0.4 }
  const sum = near(best).reduce((t, x) => ({ w: t.w + x.w, r: t.r + x.r, g: t.g + x.g, b: t.b + x.b }))
  return toHsl(sum.r / sum.w, sum.g / sum.w, sum.b / sum.w)
}

const clamp = (n: number, min: number, max: number): number => Math.min(max, Math.max(min, n))
const css = ({ h, s, l }: Hsl): string => `hsl(${Math.round(h)} ${Math.round(s * 100)}% ${Math.round(l * 100)}%)`
const isGray = (c: Hsl): boolean => c.s <= 0.08

/** Tinte vivo para fondos y brillos. */
export function toTint(c: Hsl): string {
  return css({ h: c.h, s: isGray(c) ? c.s : clamp(c.s * 1.25 + 0.08, 0.2, 0.85), l: clamp(c.l, 0.46, 0.62) })
}

/** Contraste del blanco sobre un color (4.5 = se lee bien). */
export function whiteContrast({ h, s, l }: Hsl): number {
  const channel = (n: number): number => {
    const k = (n + h / 30) % 12
    const v = l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
  }
  return 1.05 / (0.2126 * channel(0) + 0.7152 * channel(8) + 0.0722 * channel(4) + 0.05)
}

/** El mismo color, oscurecido lo justo para llevar texto blanco encima. */
export function forWhiteText(c: Hsl): Hsl {
  const out = { h: c.h, s: isGray(c) ? c.s : clamp(c.s * 1.1, 0.28, 0.78), l: clamp(c.l, 0.3, 0.46) }
  while (whiteContrast(out) < 5 && out.l > 0.12) out.l -= 0.01
  return out
}

/* ---- Lectura de imágenes, con memoria ---- */
const STORE = 'cover-colors:1'
const STORE_MAX = 300
const known = new Map<string, Hsl>()
try {
  for (const [url, c] of JSON.parse(localStorage.getItem(STORE) ?? '[]') as [string, Hsl][]) known.set(url, c)
} catch {
  /* sin memoria previa */
}
let saving: number | undefined
function remember(url: string, color: Hsl): void {
  known.set(url, color)
  if (known.size > STORE_MAX) known.delete(known.keys().next().value!)
  window.clearTimeout(saving)
  saving = window.setTimeout(() => {
    try {
      localStorage.setItem(STORE, JSON.stringify([...known]))
    } catch {
      /* sin espacio: se vuelve a calcular */
    }
  }, 1000)
}

/** Para sacar el color basta la versión mínima de la imagen (~3 KB). */
function tiny(url: string): string {
  if (/googleusercontent\.com|ggpht\.com/.test(url)) return url.replace(/=w\d+-h\d+/, '=w60-h60').replace(/=s\d+/, '=s60')
  return url.replace(/^(https:\/\/i\d*\.ytimg\.com\/vi\/[\w-]{11})\/\w+\.jpg.*$/, '$1/default.jpg')
}

function read(url: string): Promise<Hsl | null> {
  return new Promise((resolve) => {
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.referrerPolicy = 'no-referrer'
    img.onload = () => {
      try {
        const canvas = document.createElement('canvas')
        canvas.width = canvas.height = SIZE
        const ctx = canvas.getContext('2d', { willReadFrequently: true })
        if (!ctx) return resolve(null)
        const side = Math.min(img.naturalWidth, img.naturalHeight) // el cuadrado que se ve en las tarjetas
        ctx.drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, SIZE, SIZE)
        resolve(pickColor(ctx.getImageData(0, 0, SIZE, SIZE).data, SIZE))
      } catch {
        resolve(null) // imagen bloqueada por CORS
      }
    }
    img.onerror = () => resolve(null)
    img.src = url
  })
}

const reading = new Map<string, Promise<Hsl | null>>()
/** Color de una portada; null si no se puede leer. */
export function coverColor(url: string): Promise<Hsl | null> {
  const hit = known.get(url)
  if (hit) return Promise.resolve(hit)
  let job = reading.get(url)
  if (!job) {
    const small = tiny(url)
    job = read(small)
      .then((c) => c ?? (small === url ? null : read(url))) // sin red solo está guardada la original
      .then((c) => {
        reading.delete(url)
        if (c) remember(url, c)
        return c
      })
    reading.set(url, job)
  }
  return job
}

/** Color de la portada para teñir la interfaz; null si no se puede leer (se usa el de por defecto). */
export async function getDominantColor(url: string): Promise<string | null> {
  const color = await coverColor(url)
  return color && toTint(color)
}

/** Color de una portada, listo para poner texto blanco encima. Cambia con ella. */
export function useCoverTone(url: () => string | null | undefined): Ref<string | undefined> {
  const tone = ref<string>()
  watch(url, async (now) => {
    const hit = now ? known.get(now) : undefined
    if (hit || !now) return void (tone.value = hit && css(forWhiteText(hit)))
    const color = await coverColor(now)
    if (url() === now) tone.value = color ? css(forWhiteText(color)) : undefined
  }, { immediate: true })
  return tone
}
