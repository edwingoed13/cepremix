/* El shell puede funcionar sin conexión, pero el código de cada versión debe
   venir de la red. Un JS antiguo junto con un index nuevo rompe las rutas. */
const CACHE = 'cepremix-shell-v2'

self.addEventListener('install', (event) => {
  event.waitUntil(self.skipWaiting())
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  if (request.method !== 'GET') return
  const url = new URL(request.url)

  // No interceptar JS, CSS, API ni audio: cada build usa archivos distintos.
  if (url.origin === self.location.origin && (
    url.pathname.startsWith('/assets/') ||
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/audio/') ||
    url.pathname.startsWith('/stream/') ||
    url.pathname.startsWith('/ws') ||
    url.pathname === '/sw.js'
  )) return

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request, { cache: 'no-store' }).then((response) => {
        if (response.ok) {
          const copy = response.clone()
          event.waitUntil(caches.open(CACHE).then((cache) => cache.put('/', copy)))
        }
        return response
      }).catch(() => caches.match('/')),
    )
    return
  }

  // Caché de iconos y miniaturas, sin tocar módulos de la aplicación.
  if (request.destination === 'image' &&
    (url.origin === self.location.origin || url.hostname === 'i.ytimg.com')) {
    event.respondWith(
      caches.open(CACHE).then(async (cache) => {
        const cached = await cache.match(request)
        if (cached) return cached
        const response = await fetch(request)
        if (response.ok) event.waitUntil(cache.put(request, response.clone()))
        return response
      }),
    )
  }
})
