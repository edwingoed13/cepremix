/** Chrome y Android permiten leer una copia del audio sin intervenir su salida. */
export function canCaptureAudio(): boolean {
  return 'captureStream' in HTMLMediaElement.prototype
}

/**
 * ¿Leer las frecuencias reales? Por defecto sí, salvo en iPhone/iPad: allí hay que pasar el
 * audio por Web Audio y el sistema puede cortarlo al bloquear la pantalla.
 */
export function spectrumWanted(): boolean {
  const saved = localStorage.getItem('spectrum')
  if (saved) return saved === 'real'
  return canCaptureAudio() || window.matchMedia('(hover: hover) and (pointer: fine)').matches
}
