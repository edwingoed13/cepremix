import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { VueQueryPlugin } from '@tanstack/vue-query'
import './style.css'
import '@/shared/lib/theme' // aplica el tema guardado al arrancar (antes solo al abrir Perfil)
import App from '@/app/App.vue'
import { router } from '@/app/router'

// Una pestaña abierta antes de un despliegue puede pedir un módulo cuyo nombre
// ya cambió. Recargar una sola vez trae el HTML y los módulos de la versión nueva.
function recoverStaleBuild(): void {
  const key = 'cepremix:chunk-reload-at'
  const last = Number(sessionStorage.getItem(key) || 0)
  if (Date.now() - last < 30_000) return
  sessionStorage.setItem(key, String(Date.now()))
  window.location.reload()
}

window.addEventListener('vite:preloadError', (event) => {
  event.preventDefault()
  recoverStaleBuild()
})
router.onError((error) => {
  if (/Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module/i.test(String(error))) {
    recoverStaleBuild()
  }
})

createApp(App).use(createPinia()).use(router).use(VueQueryPlugin).mount('#app')

// PWA: registrar el service worker solo en producción (en dev interferiría con el HMR)
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    // ?v=2: Cloudflare guardó el sw.js antiguo; con otra dirección se recibe siempre el actual
    navigator.serviceWorker.register('/sw.js?v=2', { updateViaCache: 'none' })
      .then((registration) => registration.update())
      .catch(() => {})
  })
}
