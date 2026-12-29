<script setup lang="ts">
import { computed } from 'vue'
import { Play, Pause } from 'lucide-vue-next'
import type { Track } from '@/entities/track'
import { usePlayerStore } from '@/features/player/player.store'
import { isLetterboxed } from '@/shared/lib/youtube'
import EqBars from './EqBars.vue'
import ArtworkImage from './ArtworkImage.vue'

/** Acceso rápido compacto (cuadrícula de la home de Spotify). */
const props = defineProps<{ track: Track }>()
const emit = defineEmits<{ play: [] }>()

const player = usePlayerStore()
const isCurrent = computed(() => player.current?.id === props.track.id)

function onClick(): void {
  if (isCurrent.value) player.toggle()
  else emit('play')
}
</script>

<template>
  <button class="tile" :class="{ current: isCurrent }" @click="onClick">
    <span class="art"><ArtworkImage :class="{ lb: isLetterboxed(track.thumbnail) }" :src="track.thumbnail" :video-id="track.id" alt="" /></span>
    <span class="title">{{ track.title }}</span>
    <EqBars v-if="isCurrent" class="eq" :playing="player.isPlaying" />
    <span class="play-fab fab" aria-hidden="true">
      <component :is="isCurrent && player.isPlaying ? Pause : Play" :size="16" fill="currentColor" />
    </span>
  </button>
</template>

<style scoped>
.art { overflow: hidden; }
.art img { display: block; width: 100%; height: 100%; object-fit: cover; }
.tile {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  height: 56px;
  min-width: 0;
  padding: 0 var(--space-2) 0 0;
  border: 0;
  border-radius: var(--radius-sm);
  overflow: hidden;
  background: var(--card);
  box-shadow: var(--shadow-card);
  color: var(--text);
  text-align: left;
  transition: box-shadow 0.2s, transform 0.2s;
}
.tile:hover {
  background: var(--card-hover);
  box-shadow: var(--shadow-hover);
}
.tile:active {
  transform: scale(0.98);
}
.art {
  width: 56px;
  height: 56px;
  flex-shrink: 0;
  object-fit: cover;
  box-shadow: 3px 0 10px rgba(0, 0, 0, 0.18);
}
.title {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.25;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.current {
  background: var(--grad-active), var(--card);
}
.current .title {
  color: var(--accent);
}
.eq {
  flex-shrink: 0;
}
.fab {
  display: none;
  width: 34px;
  height: 34px;
  box-shadow: var(--shadow-1);
}
@media (hover: hover) {
  .tile:hover {
    transform: translateY(-2px);
  }
  .tile:hover .fab {
    display: grid;
  }
  .tile:hover .eq {
    display: none;
  }
}
@media (min-width: 1024px) {
  .tile {
    height: 64px;
  }
  .art {
    width: 64px;
    height: 64px;
  }
  .title {
    font-size: 14px;
  }
}
@media (min-width: 1800px) {
  .tile { height: 76px; }
  .art { width: 76px; height: 76px; }
  .title { font-size: 15px; }
}
</style>
