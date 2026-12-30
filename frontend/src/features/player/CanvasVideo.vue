<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useDocumentVisibility } from '@vueuse/core'

/** Bucle mudo. Se detiene con la música o al salir de la app, para no gastar batería. */
const props = defineProps<{ src: string; playing: boolean }>()
const emit = defineEmits<{ ready: [] }>()

const video = ref<HTMLVideoElement>()
const shown = ref(false)
const visibility = useDocumentVisibility()

function sync(): void {
  const el = video.value
  if (!el) return
  if (props.playing && visibility.value === 'visible') void el.play().catch(() => {}) // ahorro de batería: queda la carátula
  else el.pause()
}
function onPlaying(): void {
  if (shown.value) return
  shown.value = true
  emit('ready')
}
onMounted(() => {
  if (video.value) video.value.muted = true // Safari mira la propiedad, no el atributo
  sync()
})
watch([() => props.playing, visibility], sync)
onBeforeUnmount(() => {
  video.value?.removeAttribute('src')
  video.value?.load() // libera el decodificador en el acto
})
</script>

<template>
  <video
    ref="video"
    class="canvas"
    :class="{ shown }"
    :src="src"
    muted
    loop
    playsinline
    disablepictureinpicture
    disableremoteplayback
    preload="auto"
    aria-hidden="true"
    tabindex="-1"
    @playing="onPlaying"
  />
</template>

<style scoped>
.canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.7s ease;
}
.canvas.shown {
  opacity: 1;
}
</style>
