/**
 * Duración real en segundos. Safari suma dos veces la de los m4a por fragmentos de YouTube: una
 * canción de 3:30 dice durar 7:00 y la segunda mitad es silencio. `known`: la de los datos de la canción.
 */
export function realDuration(reported: number, known: number): number {
  return known > 0 && Math.abs(reported / 2 - known) <= Math.max(3, known * 0.05) ? reported / 2 : reported
}
