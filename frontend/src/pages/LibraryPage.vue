<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowDownCircle, Heart, ListMusic, Clock, Plus, Play, Trash2 } from 'lucide-vue-next'
import type { Track } from '@/entities/track'
import TrackRow from '@/shared/ui/TrackRow.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PlaylistCover from '@/shared/ui/PlaylistCover.vue'
import { useLibraryStore } from '@/features/library/library.store'
import { usePlayerStore } from '@/features/player/player.store'
import { useUiStore } from '@/shared/lib/ui.store'
import { isLocalTrack, saveLocalAudio } from '@/features/offline/local-audio'
import { useOfflineStore } from '@/features/offline/offline.store'

const tabs = ['Playlists', 'Sin conexión', 'Favoritos', 'Historial'] as const
type Tab = (typeof tabs)[number]

const route = useRoute()
const router = useRouter()
const lib = useLibraryStore()
const player = usePlayerStore()
const ui = useUiStore()
const offline = useOfflineStore()
const localTracks = computed(() => offline.tracks)
const fileInput = ref<HTMLInputElement | null>(null)
const importing = ref(false)

async function refreshLocal(): Promise<void> {
  try {
    await offline.refresh()
  } catch {
    ui.toast('No se pudo abrir el almacenamiento del dispositivo')
  }
}
onMounted(() => { void refreshLocal() })

async function importAudio(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length) return
  importing.value = true
  let saved = 0
  try {
    for (const file of files) {
      await saveLocalAudio(file)
      saved += 1
    }
    await refreshLocal()
    if (saved && navigator.storage?.persist) void navigator.storage.persist().catch(() => false)
    ui.toast(`${saved} archivo${saved === 1 ? '' : 's'} disponible${saved === 1 ? '' : 's'} sin conexión`)
  } catch {
    await refreshLocal()
    ui.toast(`Se guardaron ${saved} de ${files.length} archivos. Revisa el espacio disponible.`)
  } finally {
    importing.value = false
  }
}

async function removeLocal(track: Track): Promise<void> {
  const ok = await ui.confirmAction(`¿Eliminar «${track.title}» del dispositivo?`, {
    message: 'También dejará de estar disponible sin conexión.',
    confirmLabel: 'Eliminar',
    danger: true,
  })
  if (!ok) return
  try {
    await offline.remove(track.id)
    if (!isLocalTrack(track.id)) {
      ui.toast('Descarga eliminada') // sigue en favoritos y playlists: se puede oír con conexión
      return
    }
    lib.removeFromHistory(track.id)
    lib.removeFromFavorites(track.id)
    for (const playlist of lib.playlists) lib.removeTrackFromPlaylist(playlist.id, track.id)
    ui.toast('Archivo eliminado')
  } catch {
    ui.toast('No se pudo eliminar el archivo')
  }
}

const fromQuery = (): Tab => {
  const t = route.query.tab
  return tabs.includes(t as Tab) ? (t as Tab) : 'Playlists'
}
const active = ref<Tab>(fromQuery())
watch(
  () => route.query.tab,
  () => {
    if (route.name === 'library') active.value = fromQuery() // ignorar al salir de la página
  },
)
function select(t: Tab): void {
  active.value = t
  if (t === 'Sin conexión') void refreshLocal()
  void router.replace({ query: t === 'Playlists' ? {} : { tab: t } })
}

function play(list: Track[], i: number): void {
  player.playQueue(list, i)
}
async function downloadFavorites(): Promise<void> {
  if (!navigator.onLine) return ui.toast('Necesitas conexión para descargar')
  ui.toast('Descargando tus favoritos…')
  const failed = await offline.downloadAll(lib.favorites)
  ui.toast(failed ? `${failed} canciones no se pudieron descargar` : 'Favoritos disponibles sin conexión')
}
async function newPlaylist(): Promise<void> {
  const name = await ui.promptText('Nueva playlist', 'Mi playlist', { confirmLabel: 'Crear' })
  if (name) {
    lib.createPlaylist(name)
    ui.toast('Playlist creada')
  }
}
async function clearHistory(): Promise<void> {
  const ok = await ui.confirmAction('¿Borrar todo el historial?', {
    message: 'Se eliminarán las reproducciones recientes de tu biblioteca.',
    confirmLabel: 'Borrar historial',
    danger: true,
  })
  if (!ok) return
  lib.clearHistory()
  ui.toast('Historial borrado')
}
</script>

<template>
  <div class="page narrow">
    <header class="head top">
      <h1>Tu biblioteca</h1>
      <button class="icon-btn" aria-label="Nueva playlist" title="Nueva playlist" @click="newPlaylist()">
        <Plus :size="24" />
      </button>
    </header>

    <div class="chips tabs" role="tablist">
      <button
        v-for="t in tabs"
        :key="t"
        class="chip"
        :class="{ on: active === t }"
        role="tab"
        :aria-selected="active === t"
        @click="select(t)"
      >
        {{ t }}
      </button>
    </div>

    <!-- Playlists -->
    <template v-if="active === 'Playlists'">
      <!-- "Tus favoritos" destacado (Canciones que te gustan, de Spotify) -->
      <div class="liked" role="button" tabindex="0" @click="select('Favoritos')" @keydown.enter="select('Favoritos')">
        <div class="liked-txt">
          <p class="liked-t">Tus favoritos</p>
          <p class="liked-s">{{ lib.favorites.length }} canciones</p>
        </div>
        <button
          v-if="lib.favorites.length"
          class="play-fab"
          aria-label="Reproducir favoritos"
          @click.stop="play(lib.favorites, 0)"
        >
          <Play :size="20" fill="currentColor" />
        </button>
      </div>

      <ul v-if="lib.playlists.length" class="pl-grid">
        <li
          v-for="p in lib.playlists"
          :key="p.id"
          class="pl"
          role="button"
          tabindex="0"
          @click="router.push({ name: 'playlist', params: { id: p.id } })"
          @keydown.enter="router.push({ name: 'playlist', params: { id: p.id } })"
        >
          <PlaylistCover :tracks="p.tracks" :size="64" class="pl-cover" />
          <div class="pl-meta">
            <p class="pl-name">{{ p.name }}</p>
            <p class="pl-sub">Playlist · {{ p.tracks.length }} canciones</p>
          </div>
        </li>
      </ul>
      <EmptyState
        v-else
        :icon="ListMusic"
        title="Crea tu primera playlist"
        hint="Toca + arriba, o el menú ⋯ de cualquier canción"
      />
    </template>

    <!-- Favoritos -->
    <template v-else-if="active === 'Favoritos'">
      <div v-if="lib.favorites.length" class="bar-actions">
        <button class="play-fab" aria-label="Reproducir favoritos" @click="play(lib.favorites, 0)">
          <Play :size="22" fill="currentColor" />
        </button>
        <span class="count">{{ lib.favorites.length }} canciones</span>
        <button class="icon-btn" aria-label="Descargar favoritos" title="Descargar favoritos" @click="downloadFavorites"><ArrowDownCircle :size="22" /></button>
      </div>
      <ul v-if="lib.favorites.length" class="list">
        <li v-for="(t, i) in lib.favorites" :key="t.id">
          <TrackRow :track="t" :index="i" show-more @select="play(lib.favorites, i)" @more="ui.openAddToPlaylist(t, { kind: 'favorites' })" />
        </li>
      </ul>
      <EmptyState
        v-else
        :icon="Heart"
        title="Sin favoritos todavía"
        hint="Toca el corazón en el reproductor"
      />
    </template>

    <!-- Archivos elegidos por el usuario, almacenados en este navegador -->
    <template v-else-if="active === 'Sin conexión'">
      <input ref="fileInput" class="file-input" type="file" accept="audio/*,.mp3,.m4a,.aac,.ogg,.opus,.wav,.flac,.webm" multiple @change="importAudio" />
      <div class="offline-head">
        <div>
          <h2 class="history-title">Disponible sin conexión</h2>
          <p class="history-count">Las canciones que escuchas se guardan aquí solas. También puedes añadir tus propios archivos.</p>
        </div>
        <button class="import-btn" :disabled="importing" @click="fileInput?.click()">
          <Plus :size="18" /> {{ importing ? 'Guardando…' : 'Agregar archivos' }}
        </button>
      </div>
      <ul v-if="localTracks.length" class="list">
        <li v-for="(t, i) in localTracks" :key="t.id">
          <TrackRow :track="t" show-more more-label="Eliminar del dispositivo" @select="play(localTracks, i)" @more="removeLocal(t)" />
        </li>
      </ul>
      <EmptyState v-else :icon="ListMusic" title="Aún no hay música descargada" hint="Escucha una canción o toca ⋯ y «Descargar»" />
    </template>

    <!-- Historial -->
    <template v-else>
      <header v-if="lib.history.length" class="history-head">
        <div>
          <h2 class="history-title">Historial de reproducciones</h2>
          <p class="history-count">{{ lib.history.length }} canciones recientes</p>
        </div>
        <button class="clear-history" @click="clearHistory">
          <Trash2 :size="16" /> Borrar
        </button>
      </header>
      <ul v-if="lib.history.length" class="list">
        <li v-for="(t, i) in lib.history" :key="t.id">
          <TrackRow :track="t" show-more @select="play(lib.history, i)" @more="ui.openAddToPlaylist(t, { kind: 'history' })" />
        </li>
      </ul>
      <EmptyState
        v-else
        :icon="Clock"
        title="Tu historial está vacío"
        hint="Lo que reproduzcas aparecerá aquí"
      />
    </template>
  </div>
</template>

<style scoped>
.file-input { display: none; }
.offline-head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--space-4); margin-bottom: var(--space-4); }
.import-btn { display: inline-flex; align-items: center; gap: 6px; padding: 10px 14px; border: 0; border-radius: 999px; background: var(--accent); color: var(--accent-ink); font-weight: 700; cursor: pointer; }
.import-btn:disabled { opacity: .6; cursor: wait; }
.top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.tabs {
  margin: var(--space-5) calc(-1 * var(--space-4)) var(--space-6);
}
.liked {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-3);
  min-height: 148px;
  padding: var(--space-6);
  border-radius: var(--radius-lg);
  background: radial-gradient(circle at 88% 12%, rgba(101,223,155,.34), transparent 48%), linear-gradient(135deg, #244b3a, #182823 80%);
  border: 1px solid rgba(155,242,186,.17);
  color: #fff;
  cursor: pointer;
  box-shadow: var(--shadow-1);
  transition: transform 0.15s;
}
.liked:active {
  transform: scale(0.99);
}
.liked-t {
  margin: 0;
  font-size: 27px;
  font-weight: 800;
  letter-spacing: -0.04em;
}
.liked-s {
  margin: 2px 0 0;
  font-size: 14px;
  opacity: 0.9;
}
.liked .play-fab {
  background: var(--accent);
  color: var(--accent-ink);
}
.pl-grid {
  list-style: none;
  margin: var(--space-4) 0 0;
  padding: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
}
.pl {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3);
  border-radius: var(--radius);
  background: var(--surface);
  border: 1px solid var(--border);
  cursor: pointer;
  transition: background 0.12s;
}
.pl:hover {
  background: var(--surface-2);
  border-color: var(--border-strong);
}
.pl-meta {
  flex: 1;
  min-width: 0;
}
.pl-name {
  margin: 0;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pl-sub {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--text-muted);
}
.bar-actions {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  margin-bottom: var(--space-3);
}
.count {
  font-size: 14px;
  color: var(--text-muted);
}
.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}
.history-title {
  margin: 0;
  font-size: 18px;
  font-weight: 750;
  letter-spacing: -.02em;
}
.history-count {
  margin: 3px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}
.clear-history {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  flex: none;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--danger) 28%, var(--border));
  border-radius: 999px;
  background: color-mix(in srgb, var(--danger) 8%, transparent);
  color: var(--danger);
  font-size: 12px;
  font-weight: 700;
  transition: background .15s ease, transform .15s ease;
}
.clear-history:hover {
  background: color-mix(in srgb, var(--danger) 15%, transparent);
}
.clear-history:active {
  transform: scale(.96);
}

/* Desktop: playlists como tarjetas (Spotify / Apple Music) */
@media (min-width: 1024px) {
  .tabs {
    margin: var(--space-4) 0 var(--space-5);
  }
  .liked {
    min-height: 200px;
  }
  .liked-t {
    font-size: 36px;
  }
  .pl-grid {
    grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: var(--space-4);
    margin-top: var(--space-6);
  }
  .pl {
    flex-direction: column;
    align-items: stretch;
    padding: var(--space-3);
  }
  .pl-cover {
    width: 100% !important;
    height: auto !important;
    aspect-ratio: 1;
    border-radius: var(--radius-sm) !important;
    box-shadow: var(--shadow-1);
  }
}
</style>
