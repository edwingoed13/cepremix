<script setup lang="ts">
/**
 * Espectro 3D del reproductor (la escena está en spectrum3d.ts).
 * Con <audio> sigue las frecuencias reales; con el iframe de YouTube (que no deja leer su
 * sonido) hace una onda suave hasta que el reproductor pasa a <audio>.
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { usePlayerStore } from './player.store'
import { BARS, createScene, type Scene } from './spectrum3d'

const props = defineProps<{ playing: boolean }>()
const player = usePlayerStore()
const canvas = ref<HTMLCanvasElement | null>(null)
const bloom = ref<HTMLCanvasElement | null>(null)

const MIN_HZ = 40
const MAX_HZ = 12_000
// Respetar "reducir movimiento", salvo que la persona haya activado el espectro en Ajustes
const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches &&
  localStorage.getItem('spectrum') !== 'real'

const levels = new Float32Array(BARS)
const peaks = new Float32Array(BARS)
const holds = new Float32Array(BARS)
let scene: Scene | null = null
let flat: CanvasRenderingContext2D | null = null // sin WebGL2: barras planas
let glow: CanvasRenderingContext2D | null = null
let raf = 0
let last = 0
let settledFor = 0
let energy = 0
let bass = 0
let observer: ResizeObserver | null = null

/** Graves en el centro y agudos hacia los lados; cada lado toma bandas alternas. */
function realLevel(freq: Uint8Array, i: number): number {
  const fromCenter = i < BARS / 2 ? BARS / 2 - 1 - i : i - BARS / 2
  const band = fromCenter * 2 + (i < BARS / 2 ? 0 : 1)
  const hzPerBin = player.getSampleRate() / 2 / freq.length
  const edge = (n: number): number => (MIN_HZ * (MAX_HZ / MIN_HZ) ** (n / BARS)) / hzPerBin
  const from = Math.floor(edge(band))
  const to = Math.max(from + 1, Math.ceil(edge(band + 1)))
  let peak = 0
  for (let bin = from; bin < to && bin < freq.length; bin += 1) peak = Math.max(peak, freq[bin] ?? 0)
  // Contraste para que los golpes destaquen; los agudos, con menos energía, se compensan
  return Math.min(1, (peak / 255) ** 2.4 * (0.95 + 0.9 * (band / BARS)))
}

function waveLevel(i: number, seconds: number): number {
  const dome = Math.sin((Math.PI * (i + 0.5)) / BARS)
  const wave = 0.5 + 0.3 * Math.sin(seconds * 1.8 + i * 0.35) + 0.2 * Math.sin(seconds * 2.9 - i * 0.6)
  return 0.32 * dome * wave
}

function resize(): void {
  const el = canvas.value
  if (!el?.clientWidth || !el.clientHeight) return
  const dpr = Math.min(2, window.devicePixelRatio || 1)
  if (scene) scene.resize(el.clientWidth, el.clientHeight, dpr)
  else {
    el.width = el.clientWidth
    el.height = el.clientHeight
  }
  if (bloom.value) {
    bloom.value.width = Math.ceil(el.clientWidth / 4)
    bloom.value.height = Math.ceil(el.clientHeight / 4)
  }
  start()
}

function drawFlat(el: HTMLCanvasElement): void {
  if (!flat) return
  flat.clearRect(0, 0, el.width, el.height)
  const step = el.width / BARS
  levels.forEach((level, i) => {
    const size = Math.max(3, level * el.height * 0.7)
    flat!.fillStyle = `hsl(${(270 + (i / BARS) * 140) % 360} 95% 60%)`
    flat!.fillRect(i * step, el.height * 0.75 - size, step * 0.75, size)
  })
}

function draw(now: number): void {
  raf = 0
  const el = canvas.value
  if (!el) return
  const dt = Math.min(0.05, (now - last) / 1000 || 0.016)
  last = now
  const seconds = still ? 0 : now / 1000
  const freq = props.playing && !still ? player.getFrequencyData() : null
  let sum = 0
  for (let i = 0; i < BARS; i += 1) {
    const target = !props.playing ? 0 : freq ? realLevel(freq, i) : waveLevel(i, seconds)
    const current = levels[i]!
    // Sube de golpe con la música y cae con suavidad
    const level = still ? target : current + (target - current) * (1 - Math.exp(-(target > current ? 34 : 8) * dt))
    levels[i] = level
    sum += level
    // El pico se queda un instante arriba y luego baja
    if (level >= peaks[i]!) {
      peaks[i] = level
      holds[i] = 0.35
    } else if ((holds[i]! -= dt) < 0) peaks[i] = Math.max(level, peaks[i]! - dt * 0.55)
  }
  energy += (Math.min(1, (sum / BARS) * 3) - energy) * Math.min(1, dt * 6)
  const punch = freq ? (levels[BARS / 2 - 1]! + levels[BARS / 2]!) / 2 : 0
  bass += (punch - bass) * Math.min(1, dt * 12)

  if (scene) scene.render(levels, peaks, energy, bass, seconds)
  else drawFlat(el)
  if (glow && bloom.value) {
    glow.clearRect(0, 0, bloom.value.width, bloom.value.height)
    glow.drawImage(el, 0, 0, bloom.value.width, bloom.value.height)
  }
  // En pausa: dejar que todo se asiente y parar, para no gastar batería
  settledFor = props.playing || sum > 0.02 ? 0 : settledFor + dt
  if (!still && settledFor < 1.5) start()
}

function start(): void {
  if (!raf) raf = requestAnimationFrame(draw)
}

function setup(): void {
  if (!canvas.value) return
  scene = createScene(canvas.value)
  if (!scene) flat = canvas.value.getContext('2d')
  glow = bloom.value?.getContext('2d') ?? null
  resize()
}
function onLost(event: Event): void {
  event.preventDefault() // permite que el navegador lo restaure
  cancelAnimationFrame(raf)
  raf = 0
}

onMounted(() => {
  setup()
  observer = new ResizeObserver(resize)
  if (canvas.value) observer.observe(canvas.value)
})
onBeforeUnmount(() => {
  cancelAnimationFrame(raf)
  observer?.disconnect()
  canvas.value?.removeEventListener('webglcontextlost', onLost)
  scene?.destroy()
})
watch(() => props.playing, () => {
  settledFor = 0
  start()
})
</script>

<template>
  <div class="spectrum" aria-hidden="true">
    <canvas ref="canvas" class="scene" @webglcontextlost="onLost" @webglcontextrestored="setup" />
    <canvas ref="bloom" class="bloom" />
  </div>
</template>

<style scoped>
/* Escenario siempre negro: la luz de las barras necesita fondo oscuro también en tema claro */
.spectrum {
  position: relative;
  flex: none;
  width: 100%;
  height: clamp(120px, 23vh, 220px);
  overflow: hidden;
  border-radius: var(--radius-lg);
  background: radial-gradient(ellipse at 50% 72%, #14101f 0%, #07070c 55%, #020204 100%);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.06);
}
.scene, .bloom { position: absolute; inset: 0; display: block; width: 100%; height: 100%; }
.bloom { filter: blur(9px) saturate(1.5); mix-blend-mode: screen; opacity: 0.85; pointer-events: none; }
</style>
