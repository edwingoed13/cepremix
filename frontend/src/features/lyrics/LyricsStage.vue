<script setup lang="ts">
/**
 * Letra en 3D: las líneas giran sobre un cilindro y se desenfocan con la distancia. Al cambiar de
 * línea suben en cascada, cada una con su resorte. La que suena se rellena palabra por palabra
 * cuando la letra trae esos tiempos. Tocar una línea salta a ese momento.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { LocateFixed } from 'lucide-vue-next'
import { usePlayerStore } from '@/features/player/player.store'
import { activeLine, withGaps, wordProgress, type Lyrics } from './lyrics'

const props = defineProps<{ lyrics: Lyrics | null }>() // null: aún se busca
const player = usePlayerStore()

const LEAD = 0.18 // la línea entra un pelín antes de cantarse, para poder leerla
const BROWSE_MS = 3500
const ANCHOR = 0.36 // altura a la que queda la línea que suena (igual que --at)
const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches

const synced = computed(() => props.lyrics?.kind === 'synced')
const lines = computed(() => {
  const all = props.lyrics?.lines ?? []
  return synced.value ? withGaps(all) : all
})
const canSeek = computed(() => synced.value && !player.isRemote) // en una sala movería a todos
const scroller = ref<HTMLElement | null>(null)
const glow = ref<HTMLElement | null>(null)
const active = ref(-1)
/** La persona está mirando otra parte: la letra se aplana y deja de seguir a la música. */
const browsing = ref(false)

let words: HTMLElement[] = []
let moves: Animation[] = []
let raf = 0
let beat = 0
let browseTimer: number | undefined
let base = 0 // posición que dio el reproductor y cuándo: entre avisos se calcula
let baseAt = 0

function time(): number {
  const passed = player.isPlaying ? Math.min(1.5, (performance.now() - baseAt) / 1000) : 0
  return base + passed
}

function lineStyle(i: number): Record<string, string> | undefined {
  if (!synced.value) return undefined
  const offset = Math.max(-6, Math.min(6, i - Math.max(0, active.value)))
  return { '--o': String(offset), '--d': String(Math.abs(offset)) }
}

const lineEls = (): HTMLElement[] => [...(scroller.value?.querySelectorAll<HTMLElement>('.line') ?? [])]
const tops = (els: HTMLElement[]): number[] => els.map((el) => el.getBoundingClientRect().top)

/**
 * Lleva la línea que suena a su sitio. El scroll salta de golpe y cada línea se anima desde donde
 * estaba (`before`), con un retraso creciente: ese desfase es la cascada.
 */
function center(before?: number[]): void {
  const box = scroller.value
  const els = lineEls()
  const at = Math.max(0, active.value)
  const line = els[at]
  if (!box || !line || browsing.value) return
  moves.forEach((move) => move.cancel())
  moves = []
  box.scrollTop = line.offsetTop + line.offsetHeight / 2 - box.clientHeight * ANCHOR
  if (still || !before) return
  const after = tops(els)
  const { top, bottom } = box.getBoundingClientRect()
  els.forEach((el, i) => {
    const delta = (before[i] ?? after[i]!) - after[i]!
    const seen = [before[i]!, after[i]!].some((y) => y > top - 160 && y < bottom + 40)
    if (!seen || Math.abs(delta) < 1) return
    moves.push(
      el.animate([{ translate: `0 ${delta}px` }, { translate: '0 0' }], {
        duration: 780,
        delay: Math.max(0, Math.min(8, i - at + 1)) * 42,
        easing: 'cubic-bezier(0.22, 1.1, 0.36, 1)',
        fill: 'backwards',
      }),
    )
  })
}

/** Entrada: las líneas aparecen una tras otra desde abajo. */
function enter(): void {
  if (still) return
  const box = scroller.value?.getBoundingClientRect()
  if (!box) return
  lineEls()
    .filter((el) => {
      const { top, bottom } = el.getBoundingClientRect()
      return bottom > box.top && top < box.bottom
    })
    .forEach((el, i) => {
      moves.push(
        el.animate([{ translate: '0 56px', opacity: 0 }, { translate: '0 0' }], {
          duration: 800,
          delay: i * 55,
          easing: 'cubic-bezier(0.2, 0.9, 0.25, 1)',
          fill: 'backwards',
        }),
      )
    })
}

function frame(): void {
  raf = 0
  const now = time()
  if (synced.value) {
    const index = activeLine(lines.value, now + LEAD)
    if (index !== active.value) {
      const before = browsing.value ? undefined : tops(lineEls())
      words.forEach((el) => el.removeAttribute('style'))
      active.value = index
      words = []
      void nextTick(() => {
        words = [...(scroller.value?.querySelectorAll<HTMLElement>('.line.on .k, .line.on .dots i') ?? [])]
        center(before)
      })
    }
    const line = lines.value[active.value]
    const end = lines.value[active.value + 1]?.t ?? Infinity
    if (line?.words && words.length === line.words.length) {
      wordProgress(line.words, now, end).forEach((p, i) => {
        words[i]!.style.setProperty('--w', `${(p * 130 - 15).toFixed(1)}%`)
        words[i]!.style.setProperty('--p', p.toFixed(3))
      })
    } else if (line?.gap && words.length === 3) {
      // Los tres puntos se llenan a lo largo de la pausa: se ve cuánto falta para que canten
      const p = ((now - line.t!) / (end - line.t!)) * 3
      words.forEach((dot, i) => dot.style.setProperty('--p', Math.min(1, Math.max(0, p - i)).toFixed(3)))
    }
  }
  if (glow.value && !still) {
    const freq = player.isPlaying ? player.getFrequencyData() : null
    let bass = 0
    if (freq) for (let i = 1; i < 9; i += 1) bass += freq[i] ?? 0
    beat += ((bass / 8 / 255) ** 2 - beat) * 0.2
    glow.value.style.transform = `translate(-50%, -50%) scale(${(0.9 + beat * 0.45).toFixed(3)})`
    glow.value.style.opacity = (0.3 + beat * 0.6).toFixed(3)
  }
  if (player.isPlaying) start()
}
function start(): void {
  if (!raf) raf = requestAnimationFrame(frame)
}

function browse(): void {
  if (!synced.value) return
  browsing.value = true
  window.clearTimeout(browseTimer)
  browseTimer = window.setTimeout(follow, BROWSE_MS)
}
/** El impulso del dedo sigue moviendo la lista: no volver hasta que pare. */
function onScroll(): void {
  if (browsing.value) browse()
}
function follow(): void {
  window.clearTimeout(browseTimer)
  const before = tops(lineEls())
  browsing.value = false
  void nextTick(() => center(before))
}
function seek(i: number): void {
  const line = lines.value[i]
  if (!canSeek.value || line?.t === undefined) return
  player.seek(line.t)
  if (browsing.value) follow()
}

watch(
  () => [player.position, player.isPlaying],
  () => {
    base = player.position
    baseAt = performance.now()
    start()
  },
  { immediate: true },
)
watch(lines, () => {
  active.value = -1
  words = []
  browsing.value = false
  void nextTick(open)
})
/** Coloca la letra donde va la canción, sin recorrido, y la hace entrar. */
function open(): void {
  if (!lines.value.length || !scroller.value) return
  scroller.value.scrollTop = 0
  if (synced.value) active.value = activeLine(lines.value, time() + LEAD)
  void nextTick(() => {
    words = [...(scroller.value?.querySelectorAll<HTMLElement>('.line.on .k, .line.on .dots i') ?? [])]
    if (synced.value) center()
    enter()
    start()
  })
}
let observer: ResizeObserver | null = null
onMounted(() => {
  open()
  let height = scroller.value?.clientHeight
  let width = scroller.value?.clientWidth
  observer = new ResizeObserver(() => {
    const box = scroller.value
    if (!box || (box.clientHeight === height && box.clientWidth === width)) return // aviso inicial
    height = box.clientHeight
    width = box.clientWidth
    if (synced.value) center()
  })
  if (scroller.value) observer.observe(scroller.value)
})
onBeforeUnmount(() => {
  cancelAnimationFrame(raf)
  window.clearTimeout(browseTimer)
  observer?.disconnect()
})
</script>

<template>
  <section class="lyrics" :class="{ synced, browsing, still }" aria-label="Letra">
    <div ref="glow" class="glow" aria-hidden="true" />
    <div ref="scroller" class="scroller" tabindex="0" @wheel.passive="browse" @touchmove.passive="browse" @scroll.passive="onScroll">
      <div v-if="!lyrics" class="loading" role="status" aria-label="Buscando la letra"><i v-for="n in 5" :key="n" /></div>
      <p v-if="lyrics && !synced" class="note" :class="{ busy: lyrics.aligning }" role="status">
        {{ lyrics.aligning ? 'Escuchando la canción para seguir la letra…' : 'Letra sin sincronizar' }}
      </p>
      <component
        :is="canSeek ? 'button' : 'p'"
        v-for="(line, i) in lines"
        :key="i"
        class="line"
        :class="{ on: i === active, past: i < active, gap: line.gap, blank: !line.text && !line.gap }"
        :style="lineStyle(i)"
        :type="canSeek ? 'button' : undefined"
        :aria-current="synced && i === active ? 'true' : undefined"
        :aria-label="line.gap ? 'Pausa instrumental' : undefined"
        @click="seek(i)"
      >
        <span v-if="line.gap" class="dots"><i /><i /><i /></span>
        <template v-else-if="line.words"><span v-for="(word, w) in line.words" :key="w" class="w k">{{ word[1] }}</span></template>
        <!-- Sin tiempos por palabra: solo se encienden una tras otra al llegar la línea -->
        <template v-else-if="synced"><span v-for="(word, w) in line.text.split(/(?<= )/)" :key="w" class="w s" :style="{ '--i': w }">{{ word }}</span></template>
        <template v-else>{{ line.text }}</template>
      </component>
      <p v-if="lyrics" class="credit">Letra: LRCLIB</p>
    </div>
    <Transition name="fade">
      <button v-if="browsing" class="back" @click="follow"><LocateFixed :size="15" /> Volver a la música</button>
    </Transition>
  </section>
</template>

<style scoped>
.lyrics {
  --size: clamp(27px, 8.3vw, 36px);
  --at: 36%;
  --shine: color-mix(in srgb, var(--ambient) 45%, #fff);
  position: relative;
  min-height: 0;
  overflow: hidden;
  isolation: isolate;
}
/* Luz detrás de la línea que suena; late con los graves */
.glow {
  position: absolute;
  z-index: -1;
  top: var(--at);
  left: 50%;
  width: 78%; /* al latir llega justo al borde, sin cortarse */
  height: 52%;
  border-radius: 50%;
  background: radial-gradient(closest-side, color-mix(in srgb, var(--accent) 30%, var(--ambient)), transparent);
  opacity: 0.3;
  transform: translate(-50%, -50%);
  pointer-events: none;
}
.scroller {
  position: relative; /* offsetTop de las líneas se mide desde aquí */
  height: 100%;
  overflow: hidden auto;
  overscroll-behavior: contain;
  scrollbar-width: none;
  outline-offset: -2px;
  -webkit-mask-image: linear-gradient(transparent, #000 14%, #000 74%, transparent);
  mask-image: linear-gradient(transparent, #000 14%, #000 74%, transparent);
}
.scroller::-webkit-scrollbar { display: none; }
.synced .scroller::before, .synced .scroller::after { content: ''; display: block; height: var(--at); }
.synced .scroller::after { height: 60%; }

.line {
  display: block;
  width: 100%;
  margin: 0;
  padding: 9px 6px;
  border: 0;
  background: none;
  color: #fff;
  font: inherit;
  font-size: var(--size);
  font-weight: 800;
  line-height: 1.22;
  letter-spacing: -0.03em;
  text-align: left;
  text-wrap: balance;
  overflow-wrap: anywhere;
}
button.line { cursor: pointer; }
.synced .line {
  width: 93%; /* sitio para que la activa crezca sin salirse */
  transform-origin: 0 50%;
  transform: perspective(720px) translateZ(calc(var(--d) * -30px - 24px)) rotateX(calc(var(--o) * -5deg));
  opacity: calc(0.72 - var(--d) * 0.09);
  filter: blur(calc((var(--d) - 1) * 0.55px)); /* profundidad de foco: la siguiente se lee nítida */
  transition: transform 0.75s cubic-bezier(0.22, 1.1, 0.36, 1), opacity 0.5s ease, filter 0.5s ease;
}
.synced .line.past { opacity: calc(0.42 - var(--d) * 0.06); }
.synced .line.on {
  opacity: 1;
  transform: perspective(720px) translateZ(34px);
  /* relieve oscuro que la separa del fondo y halo del color de la carátula */
  filter: drop-shadow(0 2px 5px rgba(0, 0, 0, 0.35)) drop-shadow(0 0 16px color-mix(in srgb, var(--shine) 42%, transparent));
}
/* Mientras se mira otra parte: plana y toda legible */
.browsing .line, .still .line { transform: none; }
.browsing .line:not(.on), .still .line:not(.on) { filter: none; }
.browsing .line, .browsing .line.past { opacity: 0.7; }
.still .line { transition: opacity 0.2s; }
@media (hover: hover) { button.line:hover { opacity: 0.95; } }
button.line { -webkit-tap-highlight-color: transparent; }
button.line:active { opacity: 1; scale: 0.97; }

.w { display: inline-block; max-width: 100%; white-space: break-spaces; } /* conserva el espacio final */
/* Con tiempos: se rellena con luz mientras se canta y sube un poco */
.line.on .k {
  --w: -15%;
  --p: 0;
  background: linear-gradient(90deg, #fff calc(var(--w) - 15%), rgba(255, 255, 255, 0.36) calc(var(--w) + 15%));
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  transform: translateY(calc(var(--p) * -3px));
}
/* Sin tiempos: ola de luz de izquierda a derecha */
.line.on .s { animation: light 0.55s cubic-bezier(0.2, 0.9, 0.25, 1) backwards; animation-delay: calc(var(--i) * 55ms); }
@keyframes light { from { opacity: 0.36; transform: translateY(4px); } }

.dots { display: inline-flex; gap: 11px; padding: 10px 2px; }
.dots i { width: 13px; height: 13px; border-radius: 50%; background: currentColor; }
.line.gap:not(.on) { padding-block: 0; }
.line.gap:not(.on) .dots { transform: scale(0.55); transform-origin: 0 50%; opacity: 0.6; }
.line.gap.on .dots { animation: breathe 2.4s ease-in-out infinite; }
.line.gap.on .dots i { --p: 0; opacity: calc(0.3 + var(--p) * 0.7); transform: scale(calc(0.8 + var(--p) * 0.3)); }
@keyframes breathe { 50% { transform: scale(1.12); } }

.loading { display: grid; gap: 24px; padding: 30% 6px 0; animation: appear 0.4s 0.25s backwards; }
.loading i {
  height: calc(var(--size) * 0.8);
  border-radius: 10px;
  background: linear-gradient(100deg, rgba(255, 255, 255, 0.07) 35%, rgba(255, 255, 255, 0.2) 50%, rgba(255, 255, 255, 0.07) 65%) 0 0 / 300% 100%;
  animation: sweep 1.6s linear infinite;
}
.loading i:nth-child(1) { width: 72%; }
.loading i:nth-child(2) { width: 90%; }
.loading i:nth-child(3) { width: 58%; }
.loading i:nth-child(4) { width: 80%; }
.loading i:nth-child(5) { width: 44%; }
@keyframes sweep { from { background-position: 100% 0; } to { background-position: 0 0; } }
@keyframes appear { from { opacity: 0; } }

.lyrics:not(.synced) .line { --size: 22px; padding: 6px; font-weight: 650; letter-spacing: -0.015em; opacity: 0.9; }
.lyrics:not(.synced) .scroller { padding: 36px 0 60px; }
.line.blank { height: 18px; padding: 0; }
.note, .credit { margin: 0; padding: 8px 6px; color: rgba(255, 255, 255, 0.5); font-size: 12px; font-weight: 600; }
.credit { margin-top: 22px; }
.note.busy { color: var(--accent); animation: pulse 1.6s ease-in-out infinite; }
@keyframes pulse { 50% { opacity: 0.45; } }

.back {
  position: absolute;
  bottom: 14px;
  left: 50%;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 40px;
  padding: 0 16px;
  border: 0;
  border-radius: 999px;
  background: #fff;
  color: #0b0d0e;
  font-size: 13px;
  font-weight: 750;
  white-space: nowrap;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.45);
  transform: translateX(-50%);
  cursor: pointer;
}
.fade-enter-active, .fade-leave-active { transition: opacity 0.2s ease; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
@media (min-width: 1024px) {
  .lyrics { --size: clamp(28px, 2.7vw, 40px); }
  .line { padding: 11px 10px; }
}
@media (orientation: landscape) and (max-height: 520px) {
  .lyrics { --size: 20px; }
  .line { padding: 5px 4px; }
}
@media (prefers-reduced-motion: reduce) {
  .line.gap.on .dots, .line.on .s, .loading, .loading i { animation: none; }
}
</style>
