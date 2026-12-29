<script setup lang="ts">
import { computed } from 'vue'
import { ArrowDownCircle, Check, Heart, Plus, Trash2 } from 'lucide-vue-next'
import AppSheet from '@/shared/ui/AppSheet.vue'
import ArtworkImage from '@/shared/ui/ArtworkImage.vue'
import { useUiStore } from '@/shared/lib/ui.store'
import { useLibraryStore } from '@/features/library/library.store'
import { useOfflineStore } from '@/features/offline/offline.store'
import { isLocalTrack, storedIds } from '@/features/offline/local-audio'

const ui = useUiStore()
const lib = useLibraryStore()
const isFavorite = computed(() => !!ui.addTarget && lib.isFavorite(ui.addTarget.id))
const offline = useOfflineStore()
const isStored = computed(() => !!ui.addTarget && storedIds.has(ui.addTarget.id))
async function toggleDownload(): Promise<void> {
  const track = ui.addTarget
  if (!track) return
  ui.closeAddToPlaylist()
  try {
    if (storedIds.has(track.id)) {
      await offline.remove(track.id)
      ui.toast('Descarga eliminada')
      return
    }
    if (!navigator.onLine) {
      ui.toast('Necesitas conexión para descargar')
      return
    }
    ui.toast('Descargando…')
    await offline.download(track)
    ui.toast(`«${track.title}» disponible sin conexión`)
  } catch (error) {
    ui.toast(error instanceof Error ? error.message : 'No se pudo descargar')
  }
}
const removeLabel = computed(() => {
  switch (ui.addContext.kind) {
    case 'favorites':
      return ''
    case 'history':
      return 'Quitar del historial'
    case 'playlist':
      return 'Quitar de esta playlist'
    default:
      return ''
  }
})

function add(playlistId: string): void {
  if (!ui.addTarget) return
  const ok = lib.addTrackToPlaylist(playlistId, ui.addTarget)
  ui.toast(ok ? 'Añadida a la playlist' : 'Ya estaba en la playlist')
  ui.closeAddToPlaylist()
}

function toggleFavorite(): void {
  const track = ui.addTarget
  if (!track) return
  const wasFavorite = lib.isFavorite(track.id)
  lib.toggleFavorite(track)
  ui.toast(wasFavorite ? 'Quitada de favoritos' : 'Añadida a favoritos')
  ui.closeAddToPlaylist()
}

function removeFromCurrentList(): void {
  const track = ui.addTarget
  if (!track) return
  let message = 'Canción eliminada'
  switch (ui.addContext.kind) {
    case 'favorites':
      lib.removeFromFavorites(track.id)
      message = 'Quitada de favoritos'
      break
    case 'history':
      lib.removeFromHistory(track.id)
      message = 'Quitada del historial'
      break
    case 'playlist':
      lib.removeTrackFromPlaylist(ui.addContext.playlistId, track.id)
      message = 'Quitada de la playlist'
      break
    default:
      return
  }
  ui.toast(message)
  ui.closeAddToPlaylist()
}

async function createAndAdd(): Promise<void> {
  const target = ui.addTarget
  ui.closeAddToPlaylist() // cerrar esta hoja primero para que el prompt salga al frente
  const name = await ui.promptText('Nombre de la playlist', 'Mi playlist')
  if (!name || !target) return
  const p = lib.createPlaylist(name)
  lib.addTrackToPlaylist(p.id, target)
  ui.toast('Playlist creada')
}
</script>

<template>
  <AppSheet :open="!!ui.addTarget" title="Opciones de canción" @close="ui.closeAddToPlaylist()">
    <div v-if="ui.addTarget" class="track-preview">
      <ArtworkImage :src="ui.addTarget.thumbnail" :video-id="ui.addTarget.id" alt="" />
      <span class="track-copy">
        <strong>{{ ui.addTarget.title }}</strong>
        <small>{{ ui.addTarget.artist }}</small>
      </span>
    </div>
    <button class="opt favorite" :class="{ liked: isFavorite }" @click="toggleFavorite">
      <Heart :size="18" :fill="isFavorite ? 'currentColor' : 'none'" />
      <span>{{ isFavorite ? 'Quitar de favoritos' : 'Añadir a favoritos' }}</span>
      <Check v-if="isFavorite" :size="16" class="check" />
    </button>
    <button v-if="!isLocalTrack(ui.addTarget?.id ?? '')" class="opt" @click="toggleDownload">
      <ArrowDownCircle :size="18" />
      <span>{{ isStored ? 'Eliminar descarga' : 'Descargar para escuchar sin conexión' }}</span>
    </button>
    <button v-if="removeLabel" class="opt remove" @click="removeFromCurrentList">
      <Trash2 :size="18" />
      <span>{{ removeLabel }}</span>
    </button>
    <p class="section-title">GUARDAR EN PLAYLIST</p>
    <button class="opt new" @click="createAndAdd()">
      <Plus :size="18" /> Nueva playlist
    </button>
    <button v-for="p in lib.playlists" :key="p.id" class="opt" @click="add(p.id)">
      <span class="name">{{ p.name }}</span>
      <span class="cnt">{{ p.tracks.length }}</span>
    </button>
  </AppSheet>
</template>

<style scoped>
.track-preview {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin-bottom: var(--space-2);
  padding: var(--space-2);
  border-radius: var(--radius);
  border: 1px solid var(--border);
  background: var(--card);
  box-shadow: var(--shadow-card);
}
.track-preview img {
  flex: none;
  width: 48px;
  height: 48px;
  border-radius: var(--radius-sm);
  object-fit: cover;
  background: var(--surface-3);
}
.track-copy {
  display: grid;
  min-width: 0;
  gap: 3px;
}
.track-copy strong,
.track-copy small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.track-copy strong {
  color: var(--text);
  font-size: 14px;
}
.track-copy small {
  color: var(--text-muted);
  font-size: 12px;
}
.opt {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
  padding: var(--space-3);
  background: none;
  border: 0;
  border-radius: var(--radius);
  color: var(--text);
  font-size: 15px;
  text-align: left;
}
.opt {
  transition: background 0.15s;
}
@media (hover: hover) {
  .opt:hover {
    background: var(--grad-active);
  }
  .opt.remove:hover {
    background: color-mix(in srgb, var(--danger) 12%, transparent);
  }
}
.opt:active {
  background: var(--surface-2);
}
.opt .name {
  flex: 1;
}
.opt span {
  flex: 1;
}
.opt .cnt {
  flex: none;
  color: var(--text-muted);
  font-size: 13px;
}
.favorite {
  color: var(--text);
}
.favorite.liked {
  color: var(--accent);
}
.favorite .check {
  color: var(--accent);
}
.remove {
  color: var(--danger);
}
.section-title {
  margin: var(--space-3) 0 var(--space-1);
  padding: var(--space-2) var(--space-3) 0;
  border-top: 1px solid var(--border);
  color: var(--text-subtle);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: .1em;
}
.new {
  color: var(--accent);
  font-weight: 600;
}
</style>
