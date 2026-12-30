<script setup lang="ts">
import {
  ChevronDown,
  Play,
  Pause,
  SkipBack,
  SkipForward,
  Heart,
  Shuffle,
  Repeat,
  Repeat1,
  ListMusic,
  ListPlus,
  Volume1,
  Volume2,
  Radio,
  MicVocal,
} from 'lucide-vue-next'
import { computed, nextTick, ref, watch } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { useRouter } from 'vue-router'
import { usePlayerStore } from './player.store'
import { useLibraryStore } from '@/features/library/library.store'
import { useRoomStore } from '@/features/rooms/room.store'
import { useUiStore } from '@/shared/lib/ui.store'
import { mmss } from '@/shared/lib/format'
import { isLetterboxed } from '@/shared/lib/youtube'
import LyricsStage from '@/features/lyrics/LyricsStage.vue'
import { useLyrics } from '@/features/lyrics/useLyrics'
import AudioSpectrum from './AudioSpectrum.vue'
import CanvasVideo from './CanvasVideo.vue'
import { useCanvas } from './canvas'
import MarqueeText from '@/shared/ui/MarqueeText.vue'
import TrackRow from '@/shared/ui/TrackRow.vue'
import ArtworkImage from '@/shared/ui/ArtworkImage.vue'

const player = usePlayerStore()
const lib = useLibraryStore()
const room = useRoomStore()
const ui = useUiStore()
const router = useRouter()
const isDesktop = useMediaQuery('(min-width: 1024px)')

const showQueue = ref(false)
const { lyrics, searching } = useLyrics()
/** Con letra se muestra la letra; sin ella (o si se prefiere así), la carátula y el espectro. */
const wantLyrics = ref(localStorage.getItem('player:lyrics') !== 'off')
const canShow = computed(() => wantLyrics.value && (isDesktop.value || !showQueue.value))
const showLyrics = ref(!!lyrics.value && canShow.value)
// Entre dos canciones con letra la pantalla no cambia: se espera a la siguiente en el mismo sitio
watch(
  () => canShow.value && (!!lyrics.value || (showLyrics.value && searching.value)),
  (on) => morph(() => (showLyrics.value = on)),
)
/** La carátula viaja entre grande y pequeña (View Transitions); sin soporte, el cambio es directo. */
function morph(change: () => void): void {
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (isDesktop.value || calm || !document.startViewTransition) return change()
  const move = document.startViewTransition(async () => {
    change()
    await nextTick()
  })
  // Otra transición o la pestaña oculta la interrumpen: el cambio ya está hecho
  move.ready.catch(() => {})
  move.finished.catch(() => {})
}
function setLyrics(on: boolean): void {
  wantLyrics.value = on
  localStorage.setItem('player:lyrics', on ? 'on' : 'off')
}
function toggleLyrics(): void {
  setLyrics(!showLyrics.value)
  showQueue.value = false
}
/** Trozo del videoclip: a pantalla completa en el celular, dentro de la carátula en la PC. */
const { src: clip, failed: clipFailed } = useCanvas()
const clipReady = ref(false)
watch(clip, () => (clipReady.value = false))
const pct = computed(() => `${player.progress * 100}%`)
const isFav = computed(() => !!player.current && lib.isFavorite(player.current.id))
const art = computed(() => player.current?.thumbnail ?? '')

/** Lo que viene: la cola de la sala o la cola local. */
const upcoming = computed(() => (player.isRemote ? room.queue : player.upNext))

function onSeek(e: Event): void {
  player.seek(Number((e.target as HTMLInputElement).value))
}
function toggleFav(): void {
  if (player.current) lib.toggleFavorite(player.current)
}
function addToPlaylist(): void {
  if (player.current) ui.openAddToPlaylist(player.current)
}
function onVolume(e: Event): void {
  player.setVolume(Number((e.target as HTMLInputElement).value))
}
function pickUpcoming(i: number): void {
  if (player.isRemote) return // en la sala el orden lo decide la cola compartida
  player.playAt(player.index + 1 + i)
}
function openRoom(): void {
  if (!room.roomId) return
  player.closeFull()
  void router.push(`/room/${room.roomId}`)
}

// Gesto: arrastrar hacia abajo para cerrar (como Apple Music)
const dragY = ref(0)
const grabbing = ref(false)
let startY = 0
function onTouchStart(e: TouchEvent): void {
  const el = e.target as HTMLElement
  if (el.closest('input, button, .queue, .lyrics')) return // no interferir con scrubber/controles/lista
  startY = e.touches[0]?.clientY ?? 0
  grabbing.value = true
}
function onTouchMove(e: TouchEvent): void {
  if (!grabbing.value) return
  dragY.value = Math.max(0, (e.touches[0]?.clientY ?? 0) - startY)
}
function onTouchEnd(): void {
  if (!grabbing.value) return
  grabbing.value = false
  if (dragY.value > 120) player.closeFull()
  dragY.value = 0
}
</script>

<template>
  <section
    class="full"
    :class="{ grabbing, 'full--lyrics': showLyrics && !isDesktop, 'full--clip': clipReady && !isDesktop }"
    :style="dragY ? { transform: `translateY(${dragY}px)` } : undefined"
    role="dialog"
    aria-label="Reproductor"
    @touchstart.passive="onTouchStart"
    @touchmove.passive="onTouchMove"
    @touchend="onTouchEnd"
  >
    <!-- Fondo "vivo": la carátula difuminada se mueve lentamente (Apple Music) -->
    <div class="living" aria-hidden="true">
      <ArtworkImage v-if="art" class="blob b1" soft :src="art" :video-id="player.current?.id" alt="" />
      <ArtworkImage v-if="art" class="blob b2" soft :src="art" :video-id="player.current?.id" alt="" />
    </div>
    <CanvasVideo v-if="clip && !isDesktop" :key="clip" class="clip" :src="clip" :playing="player.isPlaying" @ready="clipReady = true" @failed="clipFailed" />
    <div class="scrim" />

    <div class="inner">
      <header class="topbar">
        <button class="icon-btn" aria-label="Cerrar reproductor" @click="player.closeFull()">
          <ChevronDown :size="28" />
        </button>
        <button v-if="player.isRemote" class="ctx ctx--room" @click="openRoom">
          <span class="ctx-k"><span class="live-dot green" /> Reproduciendo en la sala</span>
          <span class="ctx-v">{{ player.remote?.label }}</span>
        </button>
        <div v-else class="ctx">
          <span class="ctx-k">Reproduciendo</span>
          <span class="ctx-v">{{ player.queue.length > 1 ? `Tu cola · ${player.index + 1} de ${player.queue.length}` : 'CEPREMIX' }}</span>
        </div>
        <div class="views">
          <button
            v-if="lyrics || showLyrics"
            class="icon-btn"
            :class="{ on: showLyrics }"
            :aria-pressed="showLyrics"
            :aria-label="showLyrics ? 'Ver carátula y espectro' : 'Ver la letra'"
            @click="toggleLyrics()"
          >
            <MicVocal :size="21" />
          </button>
          <button
            class="icon-btn"
            :class="{ on: showQueue }"
            :aria-label="showQueue ? 'Ver carátula' : 'Ver a continuación'"
            @click="showQueue = !showQueue"
          >
            <ListMusic :size="22" />
          </button>
        </div>
      </header>

      <div class="layout">
        <div class="player-col" :class="{ 'with-lyrics': showLyrics && !isDesktop }">
          <!-- Carátula (se encoge al pausar, como Apple Music) o la cola en móvil -->
          <LyricsStage v-if="showLyrics && !isDesktop" :key="player.current?.id" class="lyrics-inline" :lyrics="lyrics" />
          <div v-else-if="!showQueue || isDesktop" class="art-wrap">
            <div class="art" :class="{ paused: !player.isPlaying }">
              <ArtworkImage :class="{ lb: isLetterboxed(art) }" :src="art" :video-id="player.current?.id" :alt="player.current?.title" loading="eager" />
              <CanvasVideo v-if="clip && isDesktop" :key="clip" :src="clip" :playing="player.isPlaying" @failed="clipFailed" />
            </div>
          </div>
          <div v-else class="queue queue--inline">
            <p class="q-h">A continuación</p>
            <ul v-if="upcoming.length" class="list">
              <li v-for="(t, i) in upcoming" :key="t.id + i">
                <TrackRow :track="t" dense @select="pickUpcoming(i)" />
              </li>
            </ul>
            <p v-else class="q-empty">No hay más canciones en la cola.</p>
          </div>

          <div class="info">
            <div v-if="showLyrics && !isDesktop" class="mini-art">
              <ArtworkImage :class="{ lb: isLetterboxed(art) }" :src="art" :video-id="player.current?.id" alt="" />
            </div>
            <div class="texts">
              <MarqueeText class="title" :text="player.current?.title ?? ''" />
              <p class="artist">{{ player.current?.artist }}</p>
            </div>
            <button class="icon-btn" aria-label="Añadir a playlist" @click="addToPlaylist()">
              <ListPlus :size="22" />
            </button>
            <button class="icon-btn" :class="{ on: isFav }" :aria-label="isFav ? 'Quitar de favoritos' : 'Añadir a favoritos'" @click="toggleFav()">
              <Heart :size="24" :fill="isFav ? 'currentColor' : 'none'" />
            </button>
          </div>

          <AudioSpectrum v-if="!showLyrics && (isDesktop || (!showQueue && !clipReady))" :playing="player.isPlaying" />

          <div class="scrubber">
            <input
              class="slider"
              type="range"
              min="0"
              :max="player.duration || 1"
              step="0.5"
              :value="player.position"
              :style="{ '--p': pct }"
              aria-label="Posición de la canción"
              @input="onSeek"
            />
            <div class="times">
              <span>{{ mmss(player.position) }}</span>
              <span>-{{ mmss(Math.max(0, player.duration - player.position)) }}</span>
            </div>
          </div>

          <div class="controls">
            <button
              class="icon-btn"
              :class="{ on: player.shuffle }"
              :disabled="player.isRemote"
              :aria-label="player.shuffle ? 'Desactivar aleatorio' : 'Activar aleatorio'"
              @click="player.toggleShuffle()"
            >
              <Shuffle :size="22" />
            </button>
            <button class="icon-btn big" aria-label="Anterior" @click="player.prev()">
              <SkipBack :size="32" fill="currentColor" />
            </button>
            <button class="play" :aria-label="player.isPlaying ? 'Pausar' : 'Reproducir'" @click="player.toggle()">
              <component :is="player.isPlaying ? Pause : Play" :size="32" fill="currentColor" />
            </button>
            <button class="icon-btn big" aria-label="Siguiente" @click="player.next()">
              <SkipForward :size="32" fill="currentColor" />
            </button>
            <button
              class="icon-btn"
              :class="{ on: player.repeat !== 'off' }"
              :disabled="player.isRemote"
              :aria-label="`Repetir: ${player.repeat === 'off' ? 'no' : player.repeat === 'all' ? 'todo' : 'una'}`"
              @click="player.cycleRepeat()"
            >
              <component :is="player.repeat === 'one' ? Repeat1 : Repeat" :size="22" />
            </button>
          </div>

          <div class="volume">
            <Volume1 :size="18" />
            <input
              class="slider"
              type="range"
              min="0"
              max="100"
              :value="player.volume"
              :style="{ '--p': player.volume + '%' }"
              aria-label="Volumen"
              @input="onVolume"
            />
            <Volume2 :size="18" />
          </div>
        </div>

        <!-- Desktop: panel "A continuación" siempre visible (Spotify / Apple Music) -->
        <aside v-if="isDesktop" class="side" :class="{ 'side--lyrics': showLyrics }">
          <div v-if="lyrics || showLyrics" class="tabs" role="tablist" aria-label="Panel del reproductor">
            <button role="tab" :aria-selected="showLyrics" :class="{ on: showLyrics }" @click="setLyrics(true)">Letra</button>
            <button role="tab" :aria-selected="!showLyrics" :class="{ on: !showLyrics }" @click="setLyrics(false)">A continuación</button>
          </div>
          <LyricsStage v-if="showLyrics" :key="player.current?.id" class="lyrics-side" :lyrics="lyrics" />
          <div v-else class="queue">
            <p v-if="!lyrics || player.isRemote" class="q-h">
              <template v-if="player.isRemote"><Radio :size="16" /> Cola de la sala</template>
              <template v-else>A continuación</template>
            </p>
            <ul v-if="upcoming.length" class="list">
              <li v-for="(t, i) in upcoming" :key="t.id + i">
                <TrackRow :track="t" :index="i" dense @select="pickUpcoming(i)" />
              </li>
            </ul>
            <p v-else class="q-empty">No hay más canciones en la cola.</p>
          </div>
        </aside>
      </div>
    </div>
  </section>
</template>

<style scoped>
.full {
  position: fixed;
  inset: 0;
  z-index: 60;
  overflow: hidden;
  background: var(--bg);
  color: #fff;
  --text: #fff;
  --text-muted: rgba(255, 255, 255, 0.66);
  --accent: #65df9b; /* fondo siempre oscuro: verde claro también en tema claro */
  --accent-press: #83e9ad;
  --scrollbar-thumb: rgba(255, 255, 255, 0.24);
  --row-hover: rgba(255, 255, 255, 0.08);
  transition: transform 0.25s ease;
}
.full.grabbing {
  transition: none;
}

/* ---- Fondo vivo ---- */
.living {
  position: absolute;
  inset: 0;
  overflow: hidden;
  background: color-mix(in srgb, var(--ambient) 27%, #101516);
}
.blob {
  position: absolute;
  width: 130vmax;
  height: 130vmax;
  object-fit: cover;
  border-radius: 50%;
  filter: blur(110px) saturate(.85);
  opacity: 0.34;
  transition: opacity 0.8s ease;
}
/* Con letra, el color de la carátula llena la pantalla; el velo mantiene legible el texto blanco */
.full--lyrics .blob { opacity: 0.85; filter: blur(80px) saturate(1.65) brightness(0.47); }
.full--lyrics .living { background: color-mix(in srgb, var(--ambient) 45%, #0c1011); }
.full--lyrics .scrim { background: linear-gradient(to bottom, rgba(0, 0, 0, 0.12), rgba(0, 0, 0, 0.2) 55%, rgba(0, 0, 0, 0.55)); }
.b1 {
  top: -45vmax;
  left: -35vmax;
  animation: drift1 26s ease-in-out infinite alternate;
}
.b2 {
  bottom: -55vmax;
  right: -45vmax;
  transform: rotate(180deg);
  animation: drift2 32s ease-in-out infinite alternate;
}
@keyframes drift1 {
  to {
    transform: translate(18vmax, 14vmax) rotate(40deg) scale(1.1);
  }
}
@keyframes drift2 {
  to {
    transform: translate(-16vmax, -18vmax) rotate(220deg) scale(1.15);
  }
}
.scrim {
  position: absolute;
  inset: 0;
  background: linear-gradient(to bottom, rgba(0, 0, 0, 0.28), rgba(0, 0, 0, 0.58));
}

/* ---- Contenido ---- */
.inner {
  position: relative;
  height: 100%;
  display: flex;
  flex-direction: column;
  padding: calc(env(safe-area-inset-top) + var(--space-2)) var(--space-6)
    calc(env(safe-area-inset-bottom) + var(--space-6));
}
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  margin: 0 calc(-1 * var(--space-2));
}
.views {
  display: flex;
}
.ctx {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 0;
  background: none;
  border: 0;
  color: inherit;
  padding: 0;
}
.ctx-k {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
}
.ctx-v {
  font-size: 13px;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 60vw;
}
.ctx--room .ctx-k {
  color: var(--accent);
}
.icon-btn {
  color: #fff;
  width: 44px;
  height: 44px;
}
.icon-btn:hover {
  background: rgba(255, 255, 255, 0.1);
}
.icon-btn.on {
  color: var(--accent);
}
.layout {
  flex: 1;
  min-height: 0;
  display: flex;
  gap: var(--space-10);
}
.player-col {
  flex: 1;
  min-height: 0;
  min-width: 0; /* sin esto, el título largo (nowrap) ensancha la columna y desborda */
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
  padding-top: var(--space-4);
}
.art-wrap {
  flex: 1;
  min-height: 0;
  display: grid;
  place-items: center;
}
.art {
  height: min(100%, 84vw, 360px);
  max-width: 100%;
  aspect-ratio: 1;
  border-radius: 18px;
  overflow: hidden;
  background: rgba(0, 0, 0, 0.3);
  box-shadow: 0 26px 70px rgba(0, 0, 0, 0.4);
  transition:
    transform 0.55s var(--ease-spring),
    box-shadow 0.55s ease;
}
/* ---- Videoclip de fondo (celular): sustituye a la carátula y al fondo difuminado ---- */
.full--clip .blob { display: none; }
.full--clip .art { visibility: hidden; }
.full--clip .scrim {
  background: linear-gradient(to bottom, rgba(0, 0, 0, 0.5), rgba(0, 0, 0, 0.08) 22%, rgba(0, 0, 0, 0.12) 45%, rgba(0, 0, 0, 0.82) 82%);
}
/* Con letra encima, más oscuro y parejo para leerla */
.full--clip.full--lyrics .scrim {
  background: linear-gradient(to bottom, rgba(0, 0, 0, 0.6), rgba(0, 0, 0, 0.52) 50%, rgba(0, 0, 0, 0.8));
}
.art {
  position: relative;
}
.art img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.art.paused {
  transform: scale(0.94);
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.4);
}
.info {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}
.texts {
  flex: 1;
  min-width: 0;
}
.title {
  margin: 0;
  font-size: 22px;
  font-weight: 750;
  letter-spacing: -0.035em;
}
.artist {
  margin: 4px 0 0;
  font-size: 16px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.slider {
  --fill: #fff;
}
.slider:hover,
.slider:active {
  --fill: #fff;
}
.times {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
  margin-top: 2px;
  font-variant-numeric: tabular-nums;
}
.controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.icon-btn.big {
  width: 56px;
  height: 56px;
}
.play {
  background: var(--grad-accent);
  color: var(--accent-ink);
  border: 0;
  width: 68px;
  height: 68px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.35);
  transition: transform 0.18s var(--ease-spring);
}
.play:hover {
  transform: scale(1.05);
}
.play:active {
  transform: scale(0.92);
}
.volume {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  color: var(--text-muted);
}

/* ---- Letra ---- */
.lyrics-inline {
  flex: 1;
  margin: 0 calc(-1 * var(--space-2));
}
.mini-art {
  flex: none;
  width: 48px;
  height: 48px;
  margin-right: 8px;
  border-radius: 10px;
  overflow: hidden;
  box-shadow: 0 8px 20px rgba(0, 0, 0, 0.4);
}
.mini-art img { display: block; width: 100%; height: 100%; object-fit: cover; }
.with-lyrics .title { font-size: 19px; }
.with-lyrics .artist { margin-top: 1px; font-size: 14px; }
.with-lyrics {
  gap: var(--space-3);
  padding-top: 0;
}
.with-lyrics .volume { display: none; } /* más sitio para la letra: el volumen está en los botones del teléfono */
@media (max-width: 1023px) {
  .art, .mini-art { view-transition-name: player-cover; }
  .info { view-transition-name: player-title; }
  .scrubber { view-transition-name: player-scrubber; }
  .controls { view-transition-name: player-controls; }
}

/* ---- Cola ---- */
.queue {
  min-height: 0;
  overflow-y: auto;
}
.queue--inline {
  flex: 1;
  margin: 0 calc(-1 * var(--space-2));
}
.q-h {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 var(--space-2);
  padding: 0 var(--space-2);
  font-size: 16px;
  font-weight: 800;
}
.q-empty {
  padding: 0 var(--space-2);
  color: var(--text-muted);
  font-size: 14px;
}
.queue :deep(.row:hover) {
  background: rgba(255, 255, 255, 0.1);
}
.queue :deep(.artist),
.queue :deep(.dur),
.queue :deep(.num) {
  color: rgba(255, 255, 255, 0.6);
}

/* ---- Desktop: reproductor + panel de cola ---- */
@media (min-width: 1024px) {
  .inner {
    padding: var(--space-6) var(--space-10) var(--space-8);
  }
  .views {
    visibility: hidden; /* aquí se cambia con las pestañas del panel */
  }
  .layout {
    max-width: 1200px;
    width: 100%;
    margin: 0 auto;
  }
  .player-col {
    flex: 0 1 480px;
    margin: 0 auto;
  }
  .art {
    height: min(100%, 46vh, 440px);
  }
  .side {
    flex: 1;
    min-width: 0;
    max-width: 520px;
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    padding: var(--space-5) var(--space-3);
    border-radius: var(--radius-lg);
    background: rgba(0, 0, 0, 0.22);
    backdrop-filter: blur(20px);
    align-self: stretch;
    margin-top: var(--space-4);
  }
  .side .queue {
    flex: 1;
  }
  .side--lyrics {
    max-width: 720px;
    padding: var(--space-5);
    background: rgba(0, 0, 0, 0.16);
  }
  .lyrics-side {
    flex: 1;
  }
  .tabs {
    align-self: flex-start;
    display: flex;
    gap: 4px;
    padding: 4px;
    border-radius: 999px;
    background: rgba(0, 0, 0, 0.28);
  }
  .tabs button {
    height: 36px;
    padding: 0 16px;
    border: 0;
    border-radius: 999px;
    background: transparent;
    color: var(--text-muted);
    font-size: 13px;
    font-weight: 750;
    cursor: pointer;
  }
  .tabs button.on {
    background: rgba(255, 255, 255, 0.16);
    color: #fff;
  }
}
/* Monitores anchos */
@media (min-width: 1800px) {
  .layout { max-width: 1760px; gap: 96px; }
  .player-col { flex-basis: 640px; }
  .art { height: min(100%, 54vh, 640px); }
  .side { max-width: 720px; }
  .side--lyrics { max-width: 1000px; }
  .title { font-size: 28px; }
}
/* Móvil apaisado: carátula a la izquierda, controles a la derecha */
@media (orientation: landscape) and (max-height: 520px) {
  .inner {
    padding: calc(env(safe-area-inset-top) + 4px) calc(env(safe-area-inset-right) + var(--space-6))
      calc(env(safe-area-inset-bottom) + 10px) calc(env(safe-area-inset-left) + var(--space-6));
  }
  .player-col {
    display: grid;
    flex: 1;
    grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
    grid-template-rows: auto minmax(0, 1fr) auto auto;
    gap: 6px var(--space-6);
    max-width: none;
    padding-top: 0;
  }
  .with-lyrics {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
  .art-wrap,
  .lyrics-inline,
  .queue--inline {
    grid-row: 1 / -1;
    min-height: 0;
  }
  .info,
  .player-col > :deep(.spectrum),
  .scrubber,
  .controls {
    grid-column: 2;
  }
  .player-col > :deep(.spectrum) {
    height: 100%;
    min-height: 0;
  }
  .scrubber { grid-row: 3; }
  .controls { grid-row: 4; }
  .volume { display: none; }
  .play { width: 54px; height: 54px; }
}
@media (max-height: 700px) {
  .player-col {
    gap: var(--space-3);
  }
  .play {
    width: 62px;
    height: 62px;
  }
}
</style>
<style>
/* Carátula grande <-> pequeña: las transiciones de vista solo se estilan fuera de `scoped` */
::view-transition-group(player-cover),
::view-transition-group(player-title),
::view-transition-group(player-scrubber),
::view-transition-group(player-controls) {
  animation-duration: 0.55s;
  animation-timing-function: cubic-bezier(0.22, 1.1, 0.36, 1);
}
::view-transition-old(player-cover),
::view-transition-new(player-cover) {
  height: 100%;
  object-fit: cover;
  border-radius: 14px;
}
::view-transition-old(root),
::view-transition-new(root) {
  animation-duration: 0.4s;
}
</style>
