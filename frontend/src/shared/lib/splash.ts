/**
 * Pantalla de carga de index.html (#splash): se desvanece cuando el router ya
 * resolvió la primera página (sesión comprobada -> login o inicio). Así nunca se
 * ve el sidebar un instante antes del login.
 */
const MIN_VISIBLE_MS = 900 // evita un parpadeo si todo carga muy rápido

export function hideSplash(): void {
  const el = document.getElementById('splash')
  if (!el || el.classList.contains('out')) return
  const wait = Math.max(0, MIN_VISIBLE_MS - performance.now())
  window.setTimeout(() => {
    el.classList.add('out')
    const remove = (): void => el.remove()
    el.addEventListener('transitionend', remove, { once: true })
    window.setTimeout(remove, 800) // por si no hay transición (movimiento reducido)
  }, wait)
}
