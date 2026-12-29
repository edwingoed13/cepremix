<script setup lang="ts">
import { onMounted } from 'vue'
import { Music2, Play, Shuffle, WifiOff } from 'lucide-vue-next'
import TrackRow from '@/shared/ui/TrackRow.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import { usePlayerStore } from '@/features/player/player.store'
import { useRoomStore } from '@/features/rooms/room.store'
import { useOfflineStore } from './offline.store'

const offline = useOfflineStore()
const player = usePlayerStore()
const room = useRoomStore()
onMounted(() => { void offline.refresh().catch(() => {}) })

function play(index: number): void {
  if (room.roomId) room.leave() // la sala necesita red: pasar a escuchar por tu cuenta
  player.playQueue(offline.tracks, index)
}
function shufflePlay(): void {
  if (!player.shuffle) player.toggleShuffle()
  play(Math.floor(Math.random() * offline.tracks.length))
}
</script>

<template>
  <div class="page">
    <header class="head">
      <span class="ic"><WifiOff :size="24" /></span>
      <div>
        <h1>Estás sin conexión</h1>
        <p>Puedes seguir escuchando lo que tienes guardado. El resto vuelve solo al reconectar.</p>
      </div>
    </header>

    <template v-if="offline.tracks.length">
      <div class="bar">
        <button class="play-fab" aria-label="Reproducir descargas" @click="play(0)"><Play :size="22" fill="currentColor" /></button>
        <button class="icon-btn" aria-label="Reproducir en aleatorio" title="Aleatorio" @click="shufflePlay"><Shuffle :size="20" /></button>
        <span>{{ offline.tracks.length }} {{ offline.tracks.length === 1 ? 'canción guardada' : 'canciones guardadas' }}</span>
      </div>
      <ul class="list">
        <li v-for="(track, i) in offline.tracks" :key="track.id">
          <TrackRow :track="track" :index="i" @select="play(i)" />
        </li>
      </ul>
    </template>
    <EmptyState v-else :icon="Music2" title="Aún no tienes música descargada" hint="Cuando vuelva la conexión, lo que escuches se guardará aquí" />
  </div>
</template>

<style scoped>
.head { display: flex; align-items: center; gap: var(--space-4); margin-bottom: var(--space-6); }
.head h1 { margin: 0; font-size: 26px; font-weight: 800; letter-spacing: -.03em; }
.head p { margin: 4px 0 0; color: var(--text-muted); font-size: 14px; }
.ic { flex: none; display: grid; place-items: center; width: 56px; height: 56px; border-radius: 50%; background: var(--surface-2); color: var(--text-muted); }
.bar { display: flex; align-items: center; gap: var(--space-3); margin-bottom: var(--space-3); color: var(--text-muted); font-size: 14px; }
.list { list-style: none; margin: 0; padding: 0; }
</style>
