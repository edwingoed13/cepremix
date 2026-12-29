<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { artworkSources, sharperSources } from '@/shared/lib/artwork'

const props = withDefaults(defineProps<{
  src?: string | null
  videoId?: string | null
  alt?: string
  loading?: 'eager' | 'lazy'
  /** Va difuminada de fondo: la versión pequeña basta. */
  soft?: boolean
}>(), { alt: '', loading: 'lazy' })

const candidates = computed(() => artworkSources(props.src, props.videoId))
const attempt = ref(0)
const sharp = ref('') // versión en alta, cuando ya está descargada
const wide = ref(false) // 16:9 real: no trae las bandas negras que recorta .lb
watch(() => candidates.value.join(), () => {
  attempt.value = 0
  sharp.value = ''
  wide.value = false
})
const small = computed(() => candidates.value[Math.min(attempt.value, candidates.value.length - 1)]!)
const url = computed(() => sharp.value || small.value)

function tryNext(): void {
  if (sharp.value) return void (sharp.value = '')
  if (attempt.value < candidates.value.length - 1) attempt.value += 1
}

// YouTube responde a las miniaturas inexistentes con una imagen gris de 120x90, sin error.
function onLoad(event: Event): void {
  const img = event.target as HTMLImageElement
  if (img.naturalWidth === 120 && /ytimg\.com\/.*\/(?:hq|mq|sd|maxres)/.test(url.value)) return tryNext()
  wide.value = img.naturalWidth / img.naturalHeight > 1.6
  if (!sharp.value && !props.soft) sharpen(img)
}

/** Si se ve más grande de lo que mide, trae la versión en alta y la cambia ya descargada. */
function sharpen(img: HTMLImageElement): void {
  const density = Math.min(2, window.devicePixelRatio || 1)
  const stretch = Math.max(img.clientWidth / img.naturalWidth, img.clientHeight / img.naturalHeight) * density
  if (!(stretch > 1.5)) return // en tarjetas pequeñas no se nota y gasta datos
  const from = small.value
  const options = sharperSources(from, Math.max(img.clientWidth, img.clientHeight) * density)
  const next = (i: number): void => {
    const option = options[i]
    if (!option) return
    const probe = new Image()
    probe.referrerPolicy = 'no-referrer'
    probe.onload = () => {
      if (small.value !== from) return // ya es otra canción
      if (probe.naturalWidth <= img.naturalWidth) return next(i + 1) // miniatura gris de "no existe"
      wide.value = probe.naturalWidth / probe.naturalHeight > 1.6
      sharp.value = option
    }
    probe.onerror = () => next(i + 1)
    probe.src = option
  }
  next(0)
}
</script>

<template>
  <img :src="url" :class="{ wide }" :alt="alt" :loading="loading" referrerpolicy="no-referrer" @error="tryNext" @load="onLoad" />
</template>
