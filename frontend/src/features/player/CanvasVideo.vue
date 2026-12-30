<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useDocumentVisibility } from '@vueuse/core'

/** Bucle mudo. Se detiene con la música o al salir de la app, para no gastar batería. */
const props = defineProps<{ src: string; playing: boolean }>()
const emit = defineEmits<{ ready: []; failed: [] }>()

const video = ref<HTMLVideoElement>()
const shown = ref(false)
const visibility = useDocumentVisibility()
let watchdog = 0

function sync(): void {
  const el = video.value
  if (!el) return
  window.clearTimeout(watchdog)
  if (props.playing && visibility.value === 'visible') {
    void el.play().catch((e: DOMException) => {
      // Ahorro de batería o de datos: el navegador solo deja empezar tras un toque
      if (e.name === 'NotAllowedError') {
        window.clearTimeout(watchdog)
        window.addEventListener('pointerup', sync, { once: true })
      }
    })
    if (!shown.value) watchdog = window.setTimeout(() => emit('failed'), 8000) // ya está descargado: no lo sabe leer
  } else el.pause()
}
function onPlaying(): void {
  window.clearTimeout(watchdog)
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
  window.clearTimeout(watchdog)
  window.removeEventListener('pointerup', sync)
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
    @error="src && emit('failed')"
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
