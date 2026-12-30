<script setup lang="ts">
import { computed } from 'vue'
import { useRouter, RouterLink } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { Settings, Play, ArrowUpRight, Radio, Music2 } from 'lucide-vue-next'
import type { Track } from '@/entities/track'
import TrackCard from '@/shared/ui/TrackCard.vue'
import TrackRow from '@/shared/ui/TrackRow.vue'
import MixCard from '@/shared/ui/MixCard.vue'
import QuickTile from '@/shared/ui/QuickTile.vue'
import ArtworkImage from '@/shared/ui/ArtworkImage.vue'
import RoomCard from '@/features/rooms/RoomCard.vue'
import { usePlayerStore } from '@/features/player/player.store'
import { useLibraryStore } from '@/features/library/library.store'
import { useRoomStore } from '@/features/rooms/room.store'
import { useUiStore } from '@/shared/lib/ui.store'
import { useAuthStore } from '@/features/auth/auth.store'
import UserAvatar from '@/shared/ui/UserAvatar.vue'
import { listRooms } from '@/features/rooms/rooms.api'
import { useRoomActions } from '@/features/rooms/useRoomActions'
import { recommendForYou, topArtists } from '@/features/recommendations/recommendations'
import { searchTracks } from '@/features/search/search.api'
import { useCoverTone } from '@/shared/lib/color'
import { isLetterboxed } from '@/shared/lib/youtube'
import { MOODS } from '@/features/search/browse'

const player = usePlayerStore()
const lib = useLibraryStore()
const room = useRoomStore()
const ui = useUiStore()
const auth = useAuthStore()
const router = useRouter()
const { openRoom, newRoom } = useRoomActions()

const { data: rooms, isError: roomsError } = useQuery({
  queryKey: ['rooms'],
  queryFn: listRooms,
  refetchInterval: 20_000, // oyentes y "qué suena" en vivo
})
// Primero las salas con gente, luego el resto
const sortedRooms = computed(() =>
  [...(rooms.value ?? [])].sort((a, b) => b.listeners - a.listeners),
)

/* Acceso rápido: lo último que escuchaste (cuadrícula Spotify) */
const quick = computed(() => lib.history.slice(0, 8))
const featured = computed(() => lib.history[0] ?? lib.favorites[0] ?? recs.value?.[0] ?? null)

/* Selección rápida: recomendaciones en columnas de 4 filas (YouTube Music) */
const seedTracks = computed(() => [...lib.history, ...lib.favorites])
const recsKey = computed(() => topArtists(seedTracks.value, 3).join('|') || 'default')
const { data: recs, isFetching: recsLoading } = useQuery({
  queryKey: ['recs', recsKey],
  queryFn: () => recommendForYou(seedTracks.value),
  staleTime: 10 * 60_000,
})

const heroTone = useCoverTone(() => featured.value?.thumbnail)

/* Mixes por artista (Daily Mix / "Mis mixes") */
const mixes = computed(() =>
  topArtists(seedTracks.value, 6).map((artist) => ({
    artist,
    cover: seedTracks.value.find((t) => t.artist === artist)?.thumbnail ?? '',
  })),
)
async function playMix(artist: string): Promise<void> {
  ui.toast(`Preparando mix de ${artist}…`)
  try {
    const list = await searchTracks(artist)
    if (list.length) player.playQueue(list, 0)
    else ui.toast('No encontramos canciones para este mix')
  } catch {
    ui.toast('No se pudo cargar el mix')
  }
}

function play(list: Track[], i: number): void {
  // En una sala, tocar una canción la añade a la cola compartida
  if (room.connected) {
    const t = list[i]
    if (t) room.enqueue(t)
    return
  }
  player.playQueue(list, i)
}

function mood(q: string): void {
  void router.push({ name: 'search', query: { q } })
}

const greeting = ((): string => {
  const h = new Date().getHours()
  if (h < 6) return 'Buenas noches'
  if (h < 13) return 'Buenos días'
  if (h < 20) return 'Buenas tardes'
  return 'Buenas noches'
})()
</script>

<template>
  <div class="page home">
    <div class="glow" aria-hidden="true" />

    <header class="top">
      <div class="home-heading">
        <span class="home-eyebrow">CEPREMIX <span class="eyebrow-line" /> EN VIVO</span>
        <h1 class="large-title">{{ greeting }}</h1>
      </div>
      <RouterLink
        v-if="auth.user"
        to="/settings"
        class="me settings"
        :aria-label="`Perfil de ${auth.displayName}`"
      >
        <UserAvatar :uid="auth.uid" :name="auth.displayName" :avatar-style="auth.user.avatar_style" :size="36" />
      </RouterLink>
      <RouterLink v-else to="/settings" class="icon-btn settings" aria-label="Perfil y ajustes">
        <Settings :size="22" />
      </RouterLink>
    </header>

    <section class="hero" :style="{ '--tone': heroTone }">
      <div class="hero-art" aria-hidden="true">
        <ArtworkImage v-if="featured?.thumbnail" :class="{ lb: isLetterboxed(featured.thumbnail) }" :src="featured.thumbnail" :video-id="featured.id" alt="" />
        <div v-else class="hero-symbol"><Music2 :size="58" :stroke-width="1.2" /></div>
      </div>
      <div class="hero-shade" aria-hidden="true" />
      <div class="hero-content">
        <span class="hero-kicker">{{ featured ? 'CONTINÚA ESCUCHANDO' : 'DESCUBRE ALGO NUEVO' }}</span>
        <h2>{{ featured ? featured.title : 'La música empieza aquí' }}</h2>
        <p>{{ featured ? featured.artist : 'Explora canciones y comparte la escucha en salas en vivo.' }}</p>
        <div class="hero-actions">
          <button v-if="featured" class="hero-play" @click="play([featured], 0)"><Play :size="16" fill="currentColor" /> Reproducir</button>
          <RouterLink v-else to="/search" class="hero-play"><Music2 :size="16" /> Explorar</RouterLink>
          <RouterLink to="/rooms" class="hero-secondary"><Radio :size="15" /> Ir a salas <ArrowUpRight :size="14" /></RouterLink>
        </div>
      </div>
    </section>

    <nav class="chips moods" aria-label="Estados de ánimo">
      <button v-for="m in MOODS" :key="m.label" class="chip" @click="mood(m.q)">
        <component :is="m.icon" v-if="m.icon" :size="14" />
        {{ m.label }}
      </button>
    </nav>

    <section v-if="quick.length" class="recent">
      <div class="sec-head">
        <div>
          <span class="kicker">Tu actividad</span>
          <h2>Escuchado recientemente</h2>
        </div>
        <RouterLink to="/library?tab=Historial" class="sec-link">Ver historial</RouterLink>
      </div>
      <div class="quick">
        <QuickTile v-for="(t, i) in quick" :key="t.id" :track="t" @play="play(quick, i)" />
      </div>
    </section>

    <section>
      <div class="sec-head">
        <div>
          <span class="kicker">Escuchen juntos</span>
          <h2>Salas en vivo</h2>
        </div>
        <RouterLink to="/rooms" class="sec-link">Ver todas</RouterLink>
      </div>
      <p v-if="roomsError" class="err">No se pudieron cargar las salas (¿backend en :8000?)</p>
      <div class="hscroll">
        <RoomCard v-for="r in sortedRooms" :key="r.id" :room="r" @open="openRoom(r)" />
        <RoomCard create @open="newRoom()" />
      </div>
    </section>

    <section>
      <div class="sec-head">
        <div>
          <span class="kicker">{{ seedTracks.length ? 'Según lo que escuchas' : 'Para empezar' }}</span>
          <h2>Selección rápida</h2>
        </div>
        <button
          v-if="recs && recs.length"
          class="sec-link"
          @click="play(recs, 0)"
        >
          Reproducir todo
        </button>
      </div>
      <div v-if="recsLoading && !(recs && recs.length)" class="picks">
        <div v-for="n in 8" :key="n" class="skel skel-row" />
      </div>
      <div v-else class="picks">
        <TrackRow
          v-for="(t, i) in recs ?? []"
          :key="t.id"
          :track="t"
          dense
          show-more
          @select="play(recs ?? [], i)"
          @more="ui.openAddToPlaylist(t)"
        />
      </div>
    </section>

    <section v-if="mixes.length">
      <div class="sec-head">
        <div>
          <span class="kicker">Hechos para ti</span>
          <h2>Tus mixes</h2>
        </div>
      </div>
      <div class="hscroll">
        <MixCard v-for="m in mixes" :key="m.artist" :artist="m.artist" :cover="m.cover" @click="playMix(m.artist)" />
      </div>
    </section>

    <section v-if="lib.favorites.length">
      <div class="sec-head">
        <h2>Tus favoritos</h2>
        <RouterLink to="/library?tab=Favoritos" class="sec-link">Ver todos</RouterLink>
      </div>
      <div class="hscroll">
        <TrackCard
          v-for="(t, i) in lib.favorites.slice(0, 15)"
          :key="t.id"
          :track="t"
          @play="play(lib.favorites, i)"
        />
      </div>
    </section>
  </div>
</template>

<style scoped>
/* Degradado superior teñido con la carátula que suena (Spotify) */
.glow {
  position: absolute;
  inset: 0 0 auto 0;
  height: 560px;
  background: linear-gradient(
    180deg,
    color-mix(in srgb, var(--ambient) 22%, transparent),
    transparent
  );
  pointer-events: none;
  transition: background 0.8s ease;
}
[data-theme='light'] .glow {
  background: linear-gradient(180deg, color-mix(in srgb, var(--ambient) 13%, transparent), transparent);
}
.home > :not(.glow) {
  position: relative;
}
.top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.home-heading { min-width: 0; }
.home-eyebrow { display: inline-flex; align-items: center; gap: 9px; margin-bottom: 10px; color: var(--text-muted); font-size: 10px; font-weight: 800; letter-spacing: .13em; }
.eyebrow-line { width: 3px; height: 3px; border-radius: 50%; background: var(--accent); }
.home-heading h1 { font-size: clamp(30px, 4vw, 42px); letter-spacing: -.045em; }
.hero { position: relative; display: flex; align-items: center; min-height: 220px; overflow: hidden; border: 1px solid var(--border); border-radius: 20px; --deep: color-mix(in srgb, var(--tone) 46%, #0e1416); background: var(--deep); transition: --tone .6s ease; box-shadow: 0 24px 50px -20px color-mix(in srgb, var(--tone) 80%, transparent), var(--shadow-1); isolation: isolate; margin-top: 22px !important; }
.hero-art { position: absolute; inset: 0 0 0 auto; width: 50%; overflow: hidden; opacity: .86; -webkit-mask-image: linear-gradient(90deg, transparent, #000 45%); mask-image: linear-gradient(90deg, transparent, #000 45%); }
.hero-art img { width: 100%; height: 100%; object-fit: cover; object-position: center; }
.hero-symbol { position: absolute; right: 16%; top: 20%; width: 128px; height: 128px; display: grid; place-items: center; border: 1px solid rgba(255,255,255,.15); border-radius: 24px; background: rgba(255,255,255,.06); color: #d2f5e3; transform: rotate(-8deg); }
.hero-shade { position: absolute; inset: 0; background: linear-gradient(90deg, var(--deep) 12%, color-mix(in srgb, var(--deep) 94%, transparent) 43%, color-mix(in srgb, var(--deep) 55%, transparent) 62%, color-mix(in srgb, var(--deep) 10%, transparent) 100%); }
.hero-content { position: relative; width: min(68%, 580px); padding: 28px 32px; }
.hero-kicker { color: #65df9b; font-size: 10px; font-weight: 800; letter-spacing: .13em; }
.hero h2 { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; margin: 10px 0 5px; color: #fff; font-size: clamp(25px, 3vw, 35px); line-height: 1.1; font-weight: 750; letter-spacing: -.04em; }
.hero p { margin: 0; color: rgba(255,255,255,.67); font-size: 13px; line-height: 1.4; }
.hero-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 15px; margin-top: 16px; }
.hero-play, .hero-secondary { display: inline-flex; align-items: center; justify-content: center; gap: 7px; min-height: 38px; border-radius: 9px; text-decoration: none; font-size: 12px; font-weight: 750; }
.hero-play { border: 0; padding: 0 14px; background: var(--grad-accent); box-shadow: 0 6px 18px rgba(0,0,0,.28); color: var(--accent-ink); }
.hero-play:hover { background: var(--grad-accent-hover); }
.hero-secondary { padding: 0 4px; color: #e7f0ec; }
.hero-secondary:hover { color: #65df9b; }
.hero-play:active, .hero-secondary:active { transform: scale(.97); }
.home .sec-head { margin-bottom: 16px; }
.home .sec-head .kicker { color: var(--text-muted); font-size: 11px; font-weight: 650; letter-spacing: .02em; margin-bottom: 4px; }
.moods {
  margin-top: var(--space-4);
}
/* Avatar con iniciales (YouTube Music) cuando hay sesión */
.me {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  color: #fff;
  font-size: 13px;
  font-weight: 800;
  text-decoration: none;
}
.quick {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2);
  margin-top: 0;
}
@media (max-width: 600px) {
  /* Portada a sangre completa con el texto abajo, como un cartel */
  .hero { align-items: flex-end; min-height: min(76vw, 320px); border-radius: 22px; box-shadow: 0 22px 50px -18px color-mix(in srgb, var(--tone) 80%, transparent); }
  .hero-art { inset: 0; width: 100%; opacity: 1; -webkit-mask-image: none; mask-image: none; }
  .hero-shade { background: linear-gradient(180deg, transparent 0%, color-mix(in srgb, var(--deep) 26%, transparent) 30%, color-mix(in srgb, var(--deep) 82%, transparent) 60%, var(--deep) 100%); }
  .hero-content { width: 100%; padding: 20px; }
  .hero h2 { font-size: clamp(24px, 7vw, 30px); }
  .hero p { font-size: 14px; }
  .hero-actions { flex-wrap: nowrap; gap: 12px; margin-top: 14px; }
  .hero-play, .hero-secondary { min-height: 44px; border-radius: 999px; font-size: 14px; }
  .hero-play { padding: 0 18px; }
  .hero-secondary { white-space: nowrap; }
  .hero-symbol { right: -12%; top: 10%; transform: rotate(-8deg) scale(.78); }
}
.err {
  margin: 0 0 var(--space-3);
  font-size: 13px;
  color: var(--danger);
}

/* Selección rápida: columnas de 4 filas con scroll horizontal (YouTube Music) */
.picks {
  display: grid;
  grid-auto-flow: column;
  grid-template-rows: repeat(4, auto);
  grid-auto-columns: 86%;
  gap: 2px var(--space-3);
  overflow-x: auto;
  scroll-snap-type: x mandatory;
  scroll-padding-inline: var(--space-4);
  scrollbar-width: none;
  margin: 0 calc(-1 * var(--space-4));
  padding: 0 var(--space-4);
}
.picks::-webkit-scrollbar {
  display: none;
}
.picks > * {
  scroll-snap-align: start;
}
.skel-row {
  height: 56px;
  margin: 2px 0;
}

@media (min-width: 1024px) {
  .settings {
    display: none;
  }
  .quick {
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: var(--space-3);
  }
  .picks {
    grid-auto-columns: calc((100% - 2 * var(--space-4)) / 3);
    margin: 0;
    padding: 0;
    scroll-padding-inline: 0;
    gap: 2px var(--space-4);
  }
}
@media (min-width: 2200px) {
  .picks { grid-auto-columns: calc((100% - 3 * var(--space-4)) / 4); }
}
/* Monitores anchos */
@media (min-width: 1800px) {
  .hero { min-height: 320px; }
  .hero-content { width: min(60%, 860px); padding: 44px 52px; }
  .hero h2 { font-size: 50px; }
  .hero p { font-size: 16px; }
  .hero-kicker, .home-eyebrow { font-size: 12px; }
  .hero-play, .hero-secondary { min-height: 46px; font-size: 14px; }
  .hero-play { padding: 0 20px; }
}
</style>
