const PLACEHOLDER = '/artwork-placeholder.svg'

/** URLs de respaldo para una portada; nunca deja una imagen rota en pantalla. */
export function artworkSources(src?: string | null, videoId?: string | null): string[] {
  const sources = [src?.trim()]
  if (videoId && /^[\w-]{11}$/.test(videoId))
    sources.push(`https://i.ytimg.com/vi/${videoId}/mqdefault.jpg`)
  sources.push(PLACEHOLDER)
  return [...new Set(sources.filter((url): url is string => !!url))]
}
