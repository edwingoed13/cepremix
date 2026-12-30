<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { refDebounced, useLocalStorage } from '@vueuse/core'
import { useQuery } from '@tanstack/vue-query'
import { Search, ServerCrash, X, Play, Pause, Clock, UserRound } from 'lucide-vue-next'
import type { Track } from '@/entities/track'
import TrackRow from '@/shared/ui/TrackRow.vue'
import AlbumCard from '@/shared/ui/AlbumCard.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import ArtworkImage from '@/shared/ui/ArtworkImage.vue'
import { searchAll, albumTypeLabel, type MusicAlbum } from '@/features/search/search.api'
import { matchTerms } from '@/features/search/personal'
import { usePersonalSearch } from '@/features/search/usePersonalSearch'
import { GENRES, MOODS } from '@/features/search/browse'
import { usePlayerStore } from '@/features/player/player.store'
import { useRoomStore } from '@/features/rooms/room.store'
import { useUiStore } from '@/shared/lib/ui.store'

const route = useRoute()
const router = useRouter()
const player = usePlayerStore()
const room = useRoomStore()
const ui = useUiStore()

const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const debounced = refDebounced(q, 350)
const term = computed(() => debounced.value.trim())
const hasQuery = computed(() => term.value.length > 0)
/** Lo ya escuchado, guardado o descargado: sale en cada tecla, antes que la red. */
const mine = usePersonalSearch(q, () => room.connected)
const recent = useLocalStorage<string[]>('search:recent', [])

// La búsqueda vive en la URL (?q=): se puede compartir y "atrás" funciona
// (Ojo: solo mientras estemos en /search; durante la transición de salida esta
// página sigue viva y no debe tocar la URL ni el estado de la página siguiente.)
const onSearch = (): boolean => route.name === 'search'
watch(term, (t) => {
  if (onSearch()) void router.replace({ query: t ? { q: t } : {} })
  showAllSongs.value = false
  showAllVideos.value = false
})
// Chips/géneros de otras pantallas cambian ?q= mientras esta página está montada
watch(
  () => route.query.q,
  (v) => {
    if (!onSearch()) return
    const s = typeof v === 'string' ? v : ''
    if (s.trim() !== term.value) q.value = s
  },
)

const { data: results, isFetching, isError } = useQuery({
  queryKey: ['search-all', term],
  queryFn: () => searchAll(term.value),
  enabled: hasQuery,
  staleTime: 5 * 60_000,
})

const SONGS_PREVIEW = 6
const VIDEOS_PREVIEW = 5
const showAllSongs = ref(false)
const showAllVideos = ref(false)

const top = computed(() => results.value?.top ?? null)
const pastTerms = computed(() => matchTerms(recent.value, q.value))
const songs = computed(() => {
  const own = new Set(mine.value.map((t) => t.id)) // ya salen arriba
  return (results.value?.songs ?? []).filter((t) => !own.has(t.id))
})
const videos = computed(() => results.value?.videos ?? [])
const mixes = computed(() => results.value?.mixes ?? [])
const albums = computed(() => results.value?.albums ?? [])
const artists = computed(() => results.value?.artists ?? [])
const visibleSongs = computed(() => (showAllSongs.value ? songs.value : songs.value.slice(0, SONGS_PREVIEW)))
const visibleVideos = computed(() => (showAllVideos.value ? videos.value : videos.value.slice(0, VIDEOS_PREVIEW)))
const hasAny = computed(
  () => !!top.value || songs.value.length + videos.value.length + albums.value.length + artists.value.length > 0,
)

/** Canciones que "pertenecen" al mejor resultado: lo que suena al darle ▶ */
const topQueue = computed<Track[]>(() => {
  const t = top.value
  if (!t) return songs.value
  if (t.type === 'song') return [t.track, ...songs.value.filter((s) => s.id !== t.track.id)]
  const name = (t.type === 'artist' ? t.artist.name : t.album.artist).toLowerCase()
  const own = songs.value.filter((s) => s.artist.toLowerCase().includes(name))
  return own.length ? own : songs.value
})
const topIsCurrent = computed(() => !!player.current && topQueue.value.some((t) => t.id === player.current?.id))

function remember(t: string): void {
  recent.value = [t, ...recent.value.filter((x) => x.toLowerCase() !== t.toLowerCase())].slice(0, 20)
}

function playFrom(list: Track[], i: number): void {
  const t = list[i]
  if (!t) return
  // Lo propio se encuentra a medio escribir: "me enamo" no sirve como búsqueda reciente
  if (!mine.value.some((own) => own.id === t.id)) remember(q.value.trim() || term.value)
  if (room.connected) room.enqueue(t)
  else player.playQueue(list, i)
}

function playTop(): void {
  if (topIsCurrent.value) player.toggle()
  else playFrom(topQueue.value, 0)
}

function openTop(): void {
  const t = top.value
  if (!t) return
  if (t.type === 'album') openAlbum(t.album)
  else if (t.type === 'artist') browse(t.artist.name)
  else playTop()
}

function openAlbum(a: MusicAlbum): void {
  remember(term.value)
  void router.push({ name: 'album', params: { id: a.id } })
}

function browse(query: string): void {
  q.value = query
}
</script>

<template>
  <div class="page">
    <header class="head"><h1>Buscar</h1></header>

    <div class="search-wrap">
      <label class="field searchbox">
        <Search :size="20" />
        <input
          v-model="q"
          type="search"
          placeholder="¿Qué quieres escuchar?"
          aria-label="Buscar"
          enterkeyhint="search"
        />
        <button v-if="q" class="clear" aria-label="Borrar búsqueda" @click="q = ''"><X :size="18" /></button>
      </label>
    </div>

    <p v-if="room.connected" class="ctx">
      <span class="live-dot green" /> Lo que elijas se añade a la sala
      <strong>{{ room.roomName || room.roomId }}</strong>
    </p>

    <!-- Resultados -->
    <template v-if="hasQuery || mine.length">
      <section v-if="mine.length || pastTerms.length" class="mine">
        <h2 v-if="mine.length" class="col-h">De tu música</h2>
        <ul v-if="mine.length" class="list">
          <li v-for="(t, i) in mine" :key="t.id">
            <TrackRow :track="t" dense show-more @select="playFrom([...mine, ...songs], i)" @more="ui.openAddToPlaylist(t)" />
          </li>
        </ul>
        <div v-if="pastTerms.length" class="chips past">
          <button v-for="r in pastTerms" :key="r" class="chip" @click="browse(r)"><Clock :size="13" /> {{ r }}</button>
        </div>
      </section>
      <div v-if="!hasAny && (isFetching || !hasQuery)" class="results">
        <div class="skel sk-top" />
        <div class="sk-list">
          <div v-for="n in 5" :key="n" class="skel sk-row" />
        </div>
      </div>
      <EmptyState
        v-else-if="isError"
        :icon="ServerCrash"
        :title="mine.length ? 'No se pudo buscar más' : 'No se pudo buscar'"
        hint="Revisa tu conexión e inténtalo de nuevo"
      />
      <template v-else-if="hasAny">
        <div class="results">
          <!-- Mejor resultado -->
          <section v-if="top" class="top-col">
            <h2 class="col-h">Mejor resultado</h2>
            <div class="top" :class="{ current: topIsCurrent }" role="button" tabindex="0" @click="openTop" @keydown.enter="openTop">
              <template v-if="top.type === 'artist'">
                <span class="top-art round">
                  <ArtworkImage v-if="top.artist.thumbnail" :src="top.artist.thumbnail" alt="" />
                  <UserRound v-else :size="48" />
                </span>
                <p class="top-t">{{ top.artist.name }}</p>
                <p class="top-a"><span class="pill">Artista</span></p>
              </template>
              <template v-else-if="top.type === 'album'">
                <ArtworkImage class="top-art" :src="top.album.cover" alt="" />
                <p class="top-t">{{ top.album.title }}</p>
                <p class="top-a"><span class="pill">{{ albumTypeLabel(top.album.type) }}</span> {{ top.album.artist }}</p>
              </template>
              <template v-else>
                <ArtworkImage class="top-art" :src="top.track.thumbnail" :video-id="top.track.id" alt="" />
                <p class="top-t">{{ top.track.title }}</p>
                <p class="top-a"><span class="pill">Canción</span> {{ top.track.artist }}</p>
              </template>
              <button
                v-if="topQueue.length"
                class="play-fab top-fab"
                :aria-label="topIsCurrent && player.isPlaying ? 'Pausar' : 'Reproducir'"
                @click.stop="playTop"
              >
                <component :is="topIsCurrent && player.isPlaying ? Pause : Play" :size="22" fill="currentColor" />
              </button>
            </div>
          </section>

          <!-- Canciones -->
          <section v-if="songs.length" class="songs-col">
            <h2 class="col-h">Canciones</h2>
            <ul class="list">
              <li v-for="(t, i) in visibleSongs" :key="t.id">
                <TrackRow :track="t" dense show-more @select="playFrom(songs, i)" @more="ui.openAddToPlaylist(t)" />
              </li>
            </ul>
            <button v-if="songs.length > SONGS_PREVIEW" class="sec-link more-link" @click="showAllSongs = !showAllSongs">
              {{ showAllSongs ? 'Ver menos' : `Ver las ${songs.length}` }}
            </button>
          </section>
        </div>

        <!-- Álbumes -->
        <section v-if="albums.length" class="block">
          <div class="sec-head"><h2>Álbumes</h2></div>
          <div class="hscroll">
            <AlbumCard v-for="a in albums" :key="a.id" :album="a" @select="openAlbum(a)" />
          </div>
        </section>

        <!-- Artistas -->
        <section v-if="artists.length" class="block">
          <div class="sec-head"><h2>Artistas</h2></div>
          <div class="hscroll">
            <button v-for="a in artists" :key="a.id" class="artist" :title="a.name" @click="browse(a.name)">
              <span class="artist-img">
                <ArtworkImage v-if="a.thumbnail" :src="a.thumbnail" alt="" />
                <UserRound v-else :size="40" />
              </span>
              <span class="artist-n">{{ a.name }}</span>
              <span class="artist-k">Artista</span>
            </button>
          </div>
        </section>

        <!-- Videos -->
        <section v-if="videos.length" class="block">
          <div class="sec-head"><h2>Videos</h2></div>
          <ul class="list">
            <li v-for="(t, i) in visibleVideos" :key="t.id">
              <TrackRow :track="t" dense show-more @select="playFrom(videos, i)" @more="ui.openAddToPlaylist(t)" />
            </li>
          </ul>
          <button v-if="videos.length > VIDEOS_PREVIEW" class="sec-link more-link" @click="showAllVideos = !showAllVideos">
            {{ showAllVideos ? 'Ver menos' : `Ver los ${videos.length}` }}
          </button>
        </section>

        <!-- Mixes (videos largos) -->
        <section v-if="mixes.length" class="block">
          <div class="sec-head"><h2>Mixes y recopilaciones</h2></div>
          <ul class="list">
            <li v-for="(t, i) in mixes" :key="t.id">
              <TrackRow :track="t" dense show-more @select="playFrom(mixes, i)" @more="ui.openAddToPlaylist(t)" />
            </li>
          </ul>
        </section>
      </template>
      <EmptyState v-else-if="!mine.length" :icon="Search" title="Sin resultados" hint="Prueba con otro término" />
    </template>

    <!-- Explorar (sin búsqueda) -->
    <template v-else>
      <section v-if="recent.length">
        <div class="sec-head">
          <h2>Búsquedas recientes</h2>
          <button class="sec-link" @click="recent = []">Borrar</button>
        </div>
        <div class="chips">
          <button v-for="r in recent.slice(0, 8)" :key="r" class="chip" @click="browse(r)">
            <Clock :size="13" /> {{ r }}
          </button>
        </div>
      </section>

      <section>
        <div class="sec-head"><h2>Según tu ánimo</h2></div>
        <div class="chips">
          <button v-for="m in MOODS" :key="m.label" class="chip" @click="browse(m.q)">
            <component :is="m.icon" v-if="m.icon" :size="14" /> {{ m.label }}
          </button>
        </div>
      </section>

      <section>
        <div class="sec-head"><h2>Explorar todo</h2></div>
        <div class="genres">
          <button
            v-for="g in GENRES"
            :key="g.label"
            class="genre"
            :style="{ background: g.color }"
            @click="browse(g.q)"
          >
            <span>{{ g.label }}</span>
            <i class="deco" aria-hidden="true" />
          </button>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.search-wrap {
  position: sticky;
  top: 0;
  z-index: 5;
  margin: var(--space-4) calc(-1 * var(--space-4)) 0;
  padding: var(--space-2) var(--space-4);
  /* Vidrio: deja ver el degradado del fondo y difumina lo que pasa por detrás */
  background: color-mix(in srgb, var(--page-bg) 30%, transparent);
  -webkit-backdrop-filter: blur(18px);
  backdrop-filter: blur(18px);
}
.searchbox {
  height: 54px;
  background: var(--card);
  box-shadow: var(--shadow-card);
  color: var(--text-muted);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius);
}
.searchbox:focus-within {
  background: var(--bg-elev);
  border-color: color-mix(in srgb, var(--accent) 55%, transparent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 12%, transparent);
}
.searchbox input {
  color: var(--text);
  font-weight: 500;
}
.searchbox input::placeholder {
  color: var(--text-subtle);
}
/* Quitar la X nativa (usamos la propia) */
.searchbox input::-webkit-search-cancel-button {
  -webkit-appearance: none;
}
.clear {
  min-width: 40px;
  min-height: 40px;
  margin-right: -8px;
  display: grid;
  place-items: center;
  background: none;
  border: 0;
  color: var(--text-muted);
  padding: 4px;
}
.ctx {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin: var(--space-3) 0 0;
  font-size: 13px;
  color: var(--text-muted);
}
.ctx strong {
  color: var(--accent);
}

/* Resultados: mejor resultado + canciones (Spotify) */
.results {
  display: grid;
  grid-template-columns: minmax(0, 1fr); /* sin el 0, un título largo ensancha la página entera */
  gap: var(--space-6);
  margin-top: var(--space-5);
}
.mine {
  margin-top: var(--space-5);
}
.past {
  margin-top: var(--space-3);
}
.col-h {
  margin: 0 0 var(--space-3);
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.015em;
}
.top {
  position: relative;
  padding: var(--space-5);
  border-radius: var(--radius-lg);
  background: var(--card);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-card);
  cursor: pointer;
  transition: background 0.2s;
}
.top:hover {
  background: var(--card-hover);
  box-shadow: var(--shadow-hover);
}
.top-art {
  display: grid;
  place-items: center;
  width: 104px;
  height: 104px;
  border-radius: var(--radius-sm);
  object-fit: cover;
  overflow: hidden;
  background: var(--surface-3);
  color: var(--text-subtle);
  box-shadow: var(--shadow-2);
}
.top-art.round {
  border-radius: 50%;
}
.top-art img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.top-t {
  margin: var(--space-4) 60px 0 0; /* sitio para el botón */
  font-size: 24px;
  font-weight: 800;
  letter-spacing: -0.02em;
  line-height: 1.15;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.current .top-t {
  color: var(--accent);
}
.top-a {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: var(--space-2) 60px 0 0;
  font-size: 14px;
  color: var(--text-muted);
}
.pill {
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--bg);
  color: var(--text);
  font-size: 12px;
  font-weight: 700;
}
.top-fab {
  position: absolute;
  right: var(--space-5);
  bottom: var(--space-5);
}
.more-link {
  margin: var(--space-2) 0 0 var(--space-2);
}
.block {
  margin-top: var(--space-8);
}
/* Artistas: círculos (Spotify) */
.artist {
  flex-shrink: 0;
  width: 136px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: var(--space-2);
  border: 0;
  border-radius: var(--radius);
  background: none;
  color: inherit;
  cursor: pointer;
  transition: background 0.15s;
}
.artist:hover {
  background: color-mix(in srgb, var(--text) 7%, transparent);
}
.artist-img {
  display: grid;
  place-items: center;
  width: 120px;
  height: 120px;
  margin-bottom: 6px;
  border-radius: 50%;
  overflow: hidden;
  background: var(--surface-2);
  color: var(--text-subtle);
  box-shadow: var(--shadow-1);
}
.artist-img img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.artist-n {
  max-width: 100%;
  font-size: 14px;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.artist-k {
  font-size: 12px;
  color: var(--text-muted);
}
.sk-top {
  height: 240px;
  border-radius: var(--radius-lg);
}
.sk-row {
  height: 56px;
  margin-bottom: 6px;
}

/* Géneros: tarjetas de color con forma decorativa inclinada */
.genres {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}
.genre {
  position: relative;
  overflow: hidden;
  height: 104px;
  padding: var(--space-4);
  border: 1px solid rgba(255,255,255,.1);
  border-radius: var(--radius-lg);
  color: #fff;
  text-align: left;
  font-size: 16px;
  font-weight: 800;
  letter-spacing: -0.01em;
  box-shadow: var(--shadow-cover);
  text-shadow: 0 1px 6px rgba(0, 0, 0, 0.35);
  transition: transform 0.2s;
}
.genre span {
  position: relative;
  z-index: 1;
}
.genre::before {
  content: '';
  position: absolute;
  inset: 0;
  /* Brillo arriba y sombra abajo: da volumen al color plano */
  background:
    radial-gradient(90% 120% at 100% 0%, rgba(255,255,255,.24), transparent 60%),
    linear-gradient(130deg, rgba(0,0,0,.16), rgba(0,0,0,.42));
}
.genre:active {
  transform: scale(0.97);
}
.deco {
  position: absolute;
  right: -14px;
  bottom: -10px;
  width: 64px;
  height: 64px;
  border-radius: var(--radius-sm);
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.23), rgba(255, 255, 255, 0.03));
  box-shadow: var(--shadow-1);
  transform: rotate(25deg);
}

@media (min-width: 640px) {
  .genres {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (min-width: 1024px) {
  .search-wrap {
    margin: var(--space-4) 0 0;
    padding: var(--space-2) 0;
    max-width: 560px;
  }
  .results {
    grid-template-columns: minmax(300px, 2fr) minmax(0, 3fr);
    align-items: start;
  }
  .artist {
    width: 164px;
  }
  .artist-img {
    width: 148px;
    height: 148px;
  }
  .genres {
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: var(--space-4);
  }
  .genre {
    height: 120px;
    font-size: 20px;
  }
  .deco {
    width: 84px;
    height: 84px;
  }
}
</style>
