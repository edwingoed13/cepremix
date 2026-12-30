<script setup lang="ts">
import { Play } from 'lucide-vue-next'
import { useCoverTone } from '@/shared/lib/color'
import { isLetterboxed } from '@/shared/lib/youtube'
import ArtworkImage from './ArtworkImage.vue'

const props = defineProps<{ artist: string; cover: string }>()
const tone = useCoverTone(() => props.cover)
</script>

<template>
  <button class="mix" :style="{ '--tone': tone }">
    <span class="mix-cover">
      <ArtworkImage v-if="cover" :class="{ lb: isLetterboxed(cover) }" :src="cover" alt="" />
      <span class="mix-label">MIX</span>
      <span class="mix-name">{{ artist }}</span>
      <span class="play-fab mix-fab" aria-hidden="true"><Play :size="18" fill="currentColor" /></span>
    </span>
    <span class="mix-sub">{{ artist }} y artistas similares</span>
  </button>
</template>

<style scoped>
.mix {
  flex: 0 0 auto;
  align-self: flex-start; /* todas a la misma altura aunque un texto sea más largo */
  width: 160px;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  text-align: left;
  transition: --tone 0.5s ease;
}
.mix:active {
  transform: scale(0.98);
}
.mix-cover {
  position: relative;
  display: block;
  aspect-ratio: 1;
  border-radius: 18px;
  overflow: hidden;
  background: var(--tone);
  /* La tarjeta "ilumina" lo que tiene debajo con su propio color */
  box-shadow: 0 16px 28px -14px color-mix(in srgb, var(--tone) 85%, transparent), var(--shadow-1);
  transition: box-shadow 0.3s ease;
}
.mix-cover img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.5s var(--ease-out);
}
/* 80% foto, 20% color: el de la portada, algo transparente, y se desvanece en curva corta */
.mix-cover::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  background:
    linear-gradient(to top, rgba(0, 0, 0, 0.3), transparent 26%),
    linear-gradient(
      to top,
      color-mix(in srgb, var(--tone) 90%, transparent) 0 8%,
      color-mix(in srgb, var(--tone) 78%, transparent) 15%,
      color-mix(in srgb, var(--tone) 46%, transparent) 22%,
      color-mix(in srgb, var(--tone) 16%, transparent) 29%,
      transparent 36%
    );
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.1), inset 0 1px 0 rgba(255, 255, 255, 0.16);
}
.mix-label {
  position: absolute;
  z-index: 1;
  top: 10px;
  left: 10px;
  padding: 3px 9px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--tone) 72%, rgba(0, 0, 0, 0.7));
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.18);
  color: #fff;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.12em;
}
.mix-name {
  position: absolute;
  z-index: 1;
  left: 14px;
  right: 14px;
  bottom: 12px;
  color: #fff;
  font-size: 18px;
  font-weight: 800;
  line-height: 1.2;
  letter-spacing: -0.02em;
  text-shadow: 0 1px 3px rgba(0, 0, 0, 0.45), 0 2px 14px rgba(0, 0, 0, 0.45);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.mix-fab {
  position: absolute;
  z-index: 2;
  right: 12px;
  bottom: 44px;
  width: 42px;
  height: 42px;
  opacity: 0;
  transform: translateY(8px);
  transition: opacity 0.2s, transform 0.25s var(--ease-out);
}
.mix-sub {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin-top: 12px;
  font-size: 13px;
  color: var(--text-muted);
}
@media (hover: hover) {
  .mix:hover .mix-cover {
    box-shadow: 0 24px 36px -14px var(--tone), var(--shadow-1);
  }
  .mix:hover img {
    transform: scale(1.05);
  }
  .mix:hover .mix-fab {
    opacity: 1;
    transform: translateY(0);
  }
}
@media (min-width: 1024px) {
  .mix { width: 196px; }
}
@media (min-width: 1800px) {
  .mix { width: 232px; }
  .mix-name { font-size: 20px; }
}
</style>
