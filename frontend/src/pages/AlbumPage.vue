<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { ChevronLeft, Play, Pause, Shuffle, Disc3, ServerCrash } from 'lucide-vue-next'
import TrackRow from '@/shared/ui/TrackRow.vue'
import AlbumCard from '@/shared/ui/AlbumCard.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import ArtworkImage from '@/shared/ui/ArtworkImage.vue'
import { getAlbum, albumTypeLabel, type MusicAlbum } from '@/features/search/search.api'
import { usePlayerStore } from '@/features/player/player.store'
import { useRoomStore } from '@/features/rooms/room.store'
import { useUiStore } from '@/shared/lib/ui.store'
import { getDominantColor } from '@/shared/lib/color'

const route = useRoute()
const router = useRouter()
const player = usePlayerStore()
const room = useRoomStore()
const ui = useUiStore()

const albumId = computed(() => String(route.params.id ?? ''))
const { data: album, isLoading, isError } = useQuery({
  queryKey: ['album', albumId],
  queryFn: () => getAlbum(albumId.value),
  enabled: computed(() => !!albumId.value),
  staleTime: 30 * 60_000,
})

const tracks = computed(() => album.value?.tracks ?? [])
const totalMin = computed(() => Math.round(tracks.value.reduce((s, t) => s + (t.durationSec || 0), 0) / 60))
const playingThis = computed(() => !!player.current && tracks.value.some((t) => t.id === player.current?.id))

// Cabecera teñida con el color de la portada (Spotify)
const tint = ref<string | null>(null)
watch(
  () => album.value?.cover,
  async (url) => {
    tint.value = url ? await getDominantColor(url) : null
  },
  { immediate: true },
)

function playAll(i = 0): void {
  const list = tracks.value
  const t = list[i]
  if (!t) return
  if (room.connected) room.enqueue(t)
  else player.playQueue(list, i)
}
function onMainPlay(): void {
  if (playingThis.value) player.toggle()
  else playAll(0)
}
function shufflePlay(): void {
  if (!tracks.value.length) return
  if (!player.shuffle) player.toggleShuffle()
  playAll(Math.floor(Math.random() * tracks.value.length))
}
function back(): void {
  if (window.history.length > 1) router.back()
  else void router.push('/search')
}
function openAlbum(a: MusicAlbum): void {
  void router.push({ name: 'album', params: { id: a.id } })
}
</script>

<template>
  <div class="al-page narrow">
    <header class="hero" :style="{ '--tint': tint ?? 'var(--surface-3)' }">
      <div class="hero-inner">
        <button class="icon-btn back" aria-label="Volver" @click="back">
          <ChevronLeft :size="24" />
        </button>
        <div class="hero-main">
          <span class="cover">
            <ArtworkImage v-if="album?.cover" :src="album.cover" alt="" />
            <Disc3 v-else :size="64" />
          </span>
          <div class="hero-txt">
            <p class="kicker">{{ albumTypeLabel(album?.type).toUpperCase() }}</p>
            <h1 class="title">{{ album?.title ?? (isLoading ? 'Cargando…' : 'Álbum') }}</h1>
            <p v-if="album" class="meta">
              <strong>{{ album.artist }}</strong>
              <template v-if="album.year"> · {{ album.year }}</template>
              · {{ tracks.length }} {{ tracks.length === 1 ? 'canción' : 'canciones' }}
              <template v-if="totalMin"> · {{ totalMin }} min</template>
            </p>
          </div>
        </div>
      </div>
    </header>

    <div class="page body">
      <div v-if="tracks.length" class="actions">
        <button class="play-fab big" :aria-label="playingThis && player.isPlaying ? 'Pausar' : 'Reproducir'" @click="onMainPlay">
          <component :is="playingThis && player.isPlaying ? Pause : Play" :size="24" fill="currentColor" />
        </button>
        <button class="icon-btn muted" aria-label="Reproducir en aleatorio" title="Aleatorio" @click="shufflePlay">
          <Shuffle :size="24" />
        </button>
      </div>

      <div v-if="isLoading" class="sk-list">
        <div v-for="n in 8" :key="n" class="skel sk-row" />
      </div>
      <EmptyState v-else-if="isError" :icon="ServerCrash" title="No se pudo cargar el álbum" hint="Inténtalo de nuevo en un momento" />
      <ul v-else-if="tracks.length" class="list">
        <li v-for="(t, i) in tracks" :key="t.id">
          <TrackRow :track="t" :index="i" show-more @select="playAll(i)" @more="ui.openAddToPlaylist(t)" />
        </li>
      </ul>
      <EmptyState v-else :icon="Disc3" title="Este álbum no tiene canciones disponibles" />

      <section v-if="album?.related.length" class="related">
        <div class="sec-head"><h2>También te puede gustar</h2></div>
        <div class="hscroll">
          <AlbumCard v-for="a in album.related" :key="a.id" :album="a" @select="openAlbum(a)" />
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.hero {
  background: linear-gradient(
    to bottom,
    color-mix(in srgb, var(--tint) 44%, #111516),
    color-mix(in srgb, var(--tint) 10%, var(--bg-elev))
  );
  transition: background 0.6s ease;
}
/* En claro la cabecera no se desvanece a blanco: el título es blanco */
[data-theme='light'] .hero {
  background: linear-gradient(
    150deg,
    color-mix(in srgb, var(--tint) 62%, #16282c),
    color-mix(in srgb, var(--tint) 26%, #101d20)
  );
  border-radius: 0 0 var(--radius-xl) var(--radius-xl);
  box-shadow: var(--shadow-2);
}
.hero-inner {
  padding: calc(env(safe-area-inset-top) + var(--space-3)) var(--space-4) var(--space-6);
}
.back {
  margin-left: -8px;
  color: #fff;
}
.hero-main {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-4);
  margin-top: var(--space-2);
  text-align: center;
}
.cover {
  flex-shrink: 0;
  display: grid;
  place-items: center;
  width: min(56vw, 220px);
  height: min(56vw, 220px);
  border-radius: var(--radius);
  overflow: hidden;
  background: var(--surface-2);
  color: var(--text-subtle);
  box-shadow: var(--shadow-2);
}
.cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.kicker {
  display: none;
  margin: 0;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: rgba(255, 255, 255, 0.8);
}
.title {
  margin: 0;
  font-size: 28px;
  line-height: 1.05;
  font-weight: 800;
  letter-spacing: -0.045em;
  color: #fff;
  overflow-wrap: anywhere;
}
.meta {
  margin: var(--space-2) 0 0;
  font-size: 14px;
  color: rgba(255, 255, 255, 0.75);
}
.meta strong {
  color: #fff;
}
.body {
  padding-top: var(--space-4);
}
.actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}
.play-fab.big {
  width: 56px;
  height: 56px;
}
.sk-row {
  height: 56px;
  margin-bottom: 6px;
}
.related {
  margin-top: var(--space-8);
}
@media (min-width: 1024px) {
  .hero-inner {
    padding: var(--space-6) var(--gutter) var(--space-6);
  }
  .hero-main {
    flex-direction: row;
    align-items: flex-end;
    text-align: left;
    gap: var(--space-6);
  }
  .cover {
    width: 232px;
    height: 232px;
  }
  .kicker {
    display: block;
  }
  .title {
    font-size: 64px;
    margin-top: var(--space-2);
  }
}
</style>
