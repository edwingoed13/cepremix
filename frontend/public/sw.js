// El build inserta una lista de archivos versionados para abrir la interfaz sin red.
const CACHE = 'cepremix-shell-dev'
const PRECACHE = /* build:precache */ ['/', '/icon.svg', '/favicon.svg', '/artwork-placeholder.svg', '/manifest.webmanifest']

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(PRECACHE))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => /^(cepremix-shell|sonata)-/.test(key) && key !== CACHE)
        .map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

const PAGE_TIMEOUT_MS = 5000

/** Red primero; sin red, con el servidor caído o muy lento, abrir la app guardada. */
async function openPage(request) {
  const saved = await caches.match('/', { ignoreVary: true })
  try {
    const response = await fetch(request, {
      cache: 'no-store',
      signal: saved ? AbortSignal.timeout(PAGE_TIMEOUT_MS) : undefined,
    })
    return response.status >= 500 && saved ? saved : response
  } catch {
    return saved || Response.error()
  }
}

self.addEventListener('fetch', (event) => {
  const request = event.request
  if (request.method !== 'GET') return
  const url = new URL(request.url)

  // El audio propio está en IndexedDB. Nunca guardar respuestas de /audio o /stream.
  if (url.origin === self.location.origin && (
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/audio/') ||
    url.pathname.startsWith('/canvas/') ||
    url.pathname.startsWith('/stream/') ||
    url.pathname.startsWith('/ws') ||
    url.pathname === '/sw.js'
  )) return

  if (request.mode === 'navigate') {
    event.respondWith(openPage(request))
    return
  }

  if (url.origin === self.location.origin && url.pathname.startsWith('/assets/')) {
    event.respondWith(
      caches.match(request, { ignoreVary: true }).then((cached) => cached || fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone() // clonar antes de que la página consuma la respuesta
          event.waitUntil(caches.open(CACHE).then((cache) => cache.put(request, copy)))
        }
        return response
      })),
    )
    return
  }

  // Caché de iconos y miniaturas, sin tocar módulos de la aplicación.
  if (request.destination === 'image' &&
    (url.origin === self.location.origin || /(^|\.)(ytimg|googleusercontent|ggpht)\.com$/.test(url.hostname))) {
    event.respondWith(
      caches.match(request, { ignoreVary: true }).then((cached) => cached || fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone() // clonar antes de que la página consuma la respuesta
          event.waitUntil(caches.open(CACHE).then((cache) => cache.put(request, copy)))
        }
        return response
      })),
    )
  }
})
