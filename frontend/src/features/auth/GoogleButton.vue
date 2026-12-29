<script setup lang="ts">
/** Botón oficial de Google Identity Services. Emite el ID token al elegir una cuenta. */
import { onBeforeUnmount, onMounted, ref } from 'vue'

interface GoogleId {
  initialize(options: {
    client_id: string
    callback: (response: { credential: string }) => void
    ux_mode: 'popup'
  }): void
  renderButton(parent: HTMLElement, options: Record<string, string | number>): void
}
type GoogleWindow = Window & { google?: { accounts: { id: GoogleId } } }

const props = defineProps<{ clientId: string }>()
const emit = defineEmits<{ credential: [token: string] }>()
const host = ref<HTMLElement | null>(null)
const failed = ref(false)
let alive = true

// Google solo acepta los orígenes registrados. En esta PC es localhost:8000; desde
// 127.0.0.1 o el puerto de desarrollo daría "origin_mismatch", así que se lleva allí.
const LOCAL_ORIGIN = 'http://localhost:8000'
// Google tampoco admite direcciones IP: desde la red de la oficina se usa la web pública.
const PUBLIC_ORIGIN = 'https://music.cepreuna.info'
const isLoopback = ['localhost', '127.0.0.1'].includes(location.hostname)
const isIp = /^[\d.]+$/.test(location.hostname)
const wrongLocal = isLoopback ? location.origin !== LOCAL_ORIGIN : isIp
const localUrl = (isLoopback ? LOCAL_ORIGIN : PUBLIC_ORIGIN) + location.pathname + location.search

function loadScript(): Promise<void> {
  if ((window as GoogleWindow).google?.accounts?.id) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://accounts.google.com/gsi/client?hl=es'
    script.async = true
    script.onload = () => resolve()
    script.onerror = () => {
      script.remove()
      reject(new Error('No se pudo cargar Google'))
    }
    document.head.append(script)
  })
}

async function setup(): Promise<void> {
  failed.value = false
  try {
    await loadScript()
    const id = (window as GoogleWindow).google?.accounts.id
    if (!alive || !host.value || !id) return
    id.initialize({
      client_id: props.clientId,
      callback: ({ credential }) => { if (alive) emit('credential', credential) },
      ux_mode: 'popup',
    })
    id.renderButton(host.value, {
      type: 'standard',
      theme: 'outline',
      size: 'large',
      shape: 'pill',
      text: 'continue_with',
      logo_alignment: 'center',
      locale: 'es',
      width: Math.max(200, Math.min(400, Math.floor(host.value.clientWidth))),
    })
  } catch {
    failed.value = true
  }
}

onMounted(() => { if (!wrongLocal) void setup() })
onBeforeUnmount(() => { alive = false })
</script>

<template>
  <a v-if="wrongLocal" class="google-local" :href="localUrl">Continuar con Google</a>
  <div v-else>
    <div v-show="!failed" ref="host" class="google-host" />
    <p v-if="failed" class="google-failed">
      No se pudo cargar Google. <button type="button" @click="setup">Reintentar</button>
    </p>
  </div>
</template>

<style scoped>
/* color-scheme: sin esto el iframe de Google pinta un recuadro blanco en tema oscuro */
.google-host { display: flex; justify-content: center; width: 100%; min-height: 44px; color-scheme: light; }
.google-local {
  display: grid;
  place-items: center;
  min-height: 44px;
  border: 1px solid #dadce0;
  border-radius: 999px;
  background: #fff;
  color: #3c4043;
  font-size: 14px;
  font-weight: 600;
  text-decoration: none;
}
.google-failed { margin: 0; color: var(--text-muted); font-size: 13px; text-align: center; }
.google-failed button { border: 0; background: none; color: var(--accent); font-weight: 700; }
</style>
