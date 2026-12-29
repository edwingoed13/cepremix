<script setup lang="ts">
/** Monitores anchos: lo que suena, su letra (o el espectro) y lo que sigue, sin salir de la página. */
import { computed } from 'vue'
import { Heart, Maximize2, X } from 'lucide-vue-next'
import { useLibraryStore } from '@/features/library/library.store'
import { useRoomStore } from '@/features/rooms/room.store'
import LyricsStage from '@/features/lyrics/LyricsStage.vue'
import { useLyrics } from '@/features/lyrics/useLyrics'
import { isLetterboxed } from '@/shared/lib/youtube'
import ArtworkImage from '@/shared/ui/ArtworkImage.vue'
import MarqueeText from '@/shared/ui/MarqueeText.vue'
import TrackRow from '@/shared/ui/TrackRow.vue'
import AudioSpectrum from './AudioSpectrum.vue'
import { panelWanted } from './now-panel'
import { usePlayerStore } from './player.store'

const player = usePlayerStore()
const lib = useLibraryStore()
const room = useRoomStore()
const { lyrics } = useLyrics()

const track = computed(() => player.current)
const isFav = computed(() => !!track.value && lib.isFavorite(track.value.id))
const upcoming = computed(() => (player.isRemote ? room.queue : player.upNext).slice(0, 3))

function pick(i: number): void {
  if (!player.isRemote) player.playAt(player.index + 1 + i) // en la sala el orden es de todos
}
</script>

<template>
  <aside v-if="track" class="panel" aria-label="Sonando ahora">
    <header class="head">
      <h2>{{ player.isRemote ? 'Sonando en la sala' : 'Sonando ahora' }}</h2>
      <button class="icon-btn" aria-label="Pantalla completa" title="Pantalla completa" @click="player.openFull()"><Maximize2 :size="16" /></button>
      <button class="icon-btn" aria-label="Ocultar panel" title="Ocultar panel" @click="panelWanted = false"><X :size="18" /></button>
    </header>

    <div class="stage">
      <button class="cover" aria-label="Abrir reproductor" @click="player.openFull()">
        <!-- La carátula entera, sobre ella misma difuminada para llenar el ancho -->
        <ArtworkImage class="back" soft :src="track.thumbnail" :video-id="track.id" alt="" />
        <ArtworkImage class="front" :class="{ lb: isLetterboxed(track.thumbnail) }" :src="track.thumbnail" :video-id="track.id" alt="" loading="eager" />
      </button>
      <div class="info">
        <div class="texts">
          <MarqueeText class="title" :text="track.title" />
          <p class="artist">{{ track.artist }}</p>
        </div>
        <button class="icon-btn" :class="{ on: isFav }" :aria-label="isFav ? 'Quitar de favoritos' : 'Añadir a favoritos'" @click="lib.toggleFavorite(track)">
          <Heart :size="22" :fill="isFav ? 'currentColor' : 'none'" />
        </button>
      </div>
    </div>

    <LyricsStage v-if="lyrics" :key="track.id" class="words" :lyrics="lyrics" />
    <AudioSpectrum v-else class="bars" :playing="player.isPlaying" />

    <section v-if="upcoming.length" class="next">
      <h3>A continuación</h3>
      <TrackRow v-for="(t, i) in upcoming" :key="t.id + i" :track="t" dense @select="pick(i)" />
    </section>
  </aside>
</template>

<style scoped>
/* Siempre oscuro y teñido con la carátula: la letra blanca se lee igual en tema claro */
.panel {
  --text: #fff;
  --text-muted: rgba(255, 255, 255, 0.66);
  --surface: rgba(255, 255, 255, 0.08);
  --accent: #65df9b;
  --scrollbar-thumb: rgba(255, 255, 255, 0.24);
  --row-hover: rgba(255, 255, 255, 0.08);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  min-height: 0;
  margin: var(--space-2) var(--space-2) var(--space-2) 0;
  padding: var(--space-3) var(--space-4) var(--space-4);
  overflow: hidden;
  border-radius: var(--radius);
  background: linear-gradient(180deg, color-mix(in srgb, var(--ambient) 42%, #0d1213), color-mix(in srgb, var(--ambient) 14%, #0b0f10) 70%);
  color: #fff;
}
.head { display: flex; align-items: center; }
.head h2 { flex: 1; margin: 0; font-size: 16px; font-weight: 750; }
.icon-btn { width: 36px; height: 36px; color: rgba(255, 255, 255, 0.8); }
.icon-btn:hover { background: rgba(255, 255, 255, 0.1); color: #fff; }
.icon-btn.on { color: var(--accent); }
.stage { position: relative; flex: none; height: min(40vh, 520px); overflow: hidden; border-radius: 16px; box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35); }
.cover { position: absolute; inset: 0; width: 100%; padding: 0; overflow: hidden; border: 0; background: rgba(0, 0, 0, 0.3); cursor: pointer; }
.cover img { position: absolute; inset: 0; width: 100%; height: 100%; }
.cover .back { object-fit: cover; scale: 1.3; filter: blur(28px) brightness(0.6) saturate(1.3); }
.cover .front { object-fit: contain; }
.info {
  position: absolute;
  inset: auto 0 0;
  display: flex;
  align-items: flex-end;
  gap: var(--space-2);
  padding: 56px 12px 12px 18px;
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.82));
  pointer-events: none; /* el clic pasa a la carátula */
}
.info .icon-btn { pointer-events: auto; }
.texts { flex: 1; min-width: 0; }
.title { font-size: clamp(21px, 1.15vw, 30px); font-weight: 750; letter-spacing: -0.03em; }
.artist { margin: 2px 0 0; overflow: hidden; color: rgba(255, 255, 255, 0.8); font-size: 15px; text-overflow: ellipsis; white-space: nowrap; }
.panel .words { --size: clamp(26px, 1.3vw, 38px); flex: 1; margin: 0 calc(-1 * var(--space-2)); }
.panel .bars { flex: 1; height: auto; min-height: 0; max-height: 420px; margin-bottom: auto; }
.next { flex: none; margin: 0 calc(-1 * var(--space-2)); }
.next h3 { margin: 0 0 4px; padding: 0 var(--space-2); font-size: 15px; font-weight: 750; }
@media (max-height: 1000px) {
  .stage { height: 36vh; }
  .next > :nth-child(n + 4) { display: none; }
}
@media (max-height: 700px) {
  .next { display: none; }
}
</style>
