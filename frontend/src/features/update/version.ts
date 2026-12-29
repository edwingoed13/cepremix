/** Archivo principal del build que cita un index.html; cambia de nombre en cada versión. */
export function buildId(html: string): string {
  return /\/assets\/index-[\w-]+\.js/.exec(html)?.[0] ?? ''
}
