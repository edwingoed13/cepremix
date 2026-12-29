<script setup lang="ts">
import { Disc3 } from 'lucide-vue-next'
import type { MusicAlbum } from '@/features/search/search.api'
import { albumTypeLabel } from '@/features/search/search.api'
import ArtworkImage from './ArtworkImage.vue'

defineProps<{ album: MusicAlbum }>()
const emit = defineEmits<{ select: [] }>()
</script>

<template>
  <button class="album" :title="`${album.title} · ${album.artist}`" @click="emit('select')">
    <span class="cover">
      <ArtworkImage v-if="album.cover" :src="album.cover" alt="" />
      <Disc3 v-else :size="40" />
    </span>
    <span class="t">{{ album.title }}</span>
    <span class="s">
      {{ albumTypeLabel(album.type) }}<template v-if="album.year"> · {{ album.year }}</template> · {{ album.artist }}
    </span>
  </button>
</template>

<style scoped>
.album {
  flex-shrink: 0;
  width: 152px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: var(--space-2);
  border: 0;
  border-radius: var(--radius);
  background: none;
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s;
}
.album:hover {
  background: var(--row-hover);
}
.cover {
  display: grid;
  place-items: center;
  aspect-ratio: 1;
  margin-bottom: 6px;
  border-radius: var(--radius-sm);
  overflow: hidden;
  background: var(--surface-2);
  color: var(--text-subtle);
  box-shadow: var(--shadow-cover);
}
.cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.4s var(--ease-out);
}
@media (hover: hover) {
  .album:hover .cover img {
    transform: scale(1.05);
  }
}
.t,
.s {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.t {
  font-size: 14px;
  font-weight: 700;
}
.s {
  font-size: 12px;
  color: var(--text-muted);
}
@media (min-width: 1024px) {
  .album {
    width: 176px;
  }
}
</style>
