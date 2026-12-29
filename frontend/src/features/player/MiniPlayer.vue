<script setup lang="ts">
import { Play, Pause, SkipForward } from 'lucide-vue-next'
import { usePlayerStore } from './player.store'
import { useRoomStore } from '@/features/rooms/room.store'
import MarqueeText from '@/shared/ui/MarqueeText.vue'
import { isLetterboxed } from '@/shared/lib/youtube'
import ArtworkImage from '@/shared/ui/ArtworkImage.vue'

const player = usePlayerStore()
const room = useRoomStore()
</script>

<template>
  <div
    class="mini"
    role="button"
    tabindex="0"
    aria-label="Abrir reproductor"
    @click="player.openFull()"
    @keydown.enter="player.openFull()"
  >
    <span class="art"><ArtworkImage :class="{ lb: isLetterboxed(player.current?.thumbnail) }" :src="player.current?.thumbnail" :video-id="player.current?.id" :alt="player.current?.title" loading="eager" /></span>
    <div class="meta">
      <MarqueeText class="title" :text="player.current?.title ?? ''" />
      <p v-if="room.active" class="artist room">
        <span class="live-dot green" /> {{ room.roomName || 'Sala' }}
      </p>
      <p v-else class="artist">{{ player.current?.artist }}</p>
    </div>

    <button
      class="ctrl"
      :aria-label="player.isPlaying ? 'Pausar' : 'Reproducir'"
      @click.stop="player.toggle()"
    >
      <component :is="player.isPlaying ? Pause : Play" :size="24" fill="currentColor" />
    </button>
    <button class="ctrl" aria-label="Siguiente" @click.stop="player.next()">
      <SkipForward :size="22" fill="currentColor" />
    </button>

    <div class="bar"><div class="bar-fill" :style="{ width: player.progress * 100 + '%' }" /></div>
  </div>
</template>

<style scoped>
.mini {
  position: fixed;
  left: var(--space-3);
  right: var(--space-3);
  bottom: calc(var(--tabbar-h) + env(safe-area-inset-bottom) + 9px);
  z-index: 45;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  height: var(--mini-h);
  padding: 0 var(--space-2) 0 var(--space-2);
  /* Cápsula de vidrio teñida con el color de la carátula */
  background: linear-gradient(100deg, color-mix(in srgb, var(--ambient) 42%, var(--bg-elev)), color-mix(in srgb, var(--ambient) 18%, var(--bg-elev)));
  border: 1px solid var(--border-strong);
  border-radius: 16px;
  box-shadow: var(--shadow-2);
  overflow: hidden;
  transition: background 0.8s ease;
}
.mini:active {
  transform: scale(0.99);
}
.art {
  width: 44px;
  height: 44px;
  border-radius: 9px;
  overflow: hidden;
  flex-shrink: 0;
  box-shadow: var(--shadow-1);
}
.art img { display: block; width: 100%; height: 100%; object-fit: cover; }
.meta {
  flex: 1;
  min-width: 0;
}
.title {
  font-size: 14px;
  font-weight: 700;
}
.artist {
  margin: 1px 0 0;
  font-size: 12px;
  color: color-mix(in srgb, var(--text) 70%, transparent);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.artist.room {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--accent);
  font-weight: 700;
}
.ctrl {
  flex-shrink: 0;
  background: none;
  border: 0;
  color: var(--text);
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  border-radius: 50%;
}
.ctrl:active {
  transform: scale(0.88);
}
.bar {
  position: absolute;
  left: var(--space-2);
  right: var(--space-2);
  bottom: 0;
  height: 2px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--text) 18%, transparent);
  overflow: hidden;
}
.bar-fill {
  height: 100%;
  background: var(--text);
  transition: width 0.25s linear;
}
</style>
