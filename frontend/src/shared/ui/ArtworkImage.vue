<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { artworkSources } from '@/shared/lib/artwork'

const props = withDefaults(defineProps<{
  src?: string | null
  videoId?: string | null
  alt?: string
  loading?: 'eager' | 'lazy'
}>(), { alt: '', loading: 'lazy' })

const candidates = computed(() => artworkSources(props.src, props.videoId))
const attempt = ref(0)
watch(candidates, () => { attempt.value = 0 })
const url = computed(() => candidates.value[Math.min(attempt.value, candidates.value.length - 1)]!)

function tryNext(): void {
  if (attempt.value < candidates.value.length - 1) attempt.value += 1
}

// YouTube responde a las miniaturas inexistentes con una imagen gris de 120x90, sin error.
function onLoad(event: Event): void {
  const img = event.target as HTMLImageElement
  if (img.naturalWidth === 120 && /ytimg\.com\/.*\/(?:hq|mq|sd|maxres)/.test(url.value)) tryNext()
}
</script>

<template>
  <img :src="url" :alt="alt" :loading="loading" referrerpolicy="no-referrer" @error="tryNext" @load="onLoad" />
</template>
