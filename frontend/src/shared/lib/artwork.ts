const PLACEHOLDER = '/artwork-placeholder.svg'

/** URLs de respaldo para una portada; nunca deja una imagen rota en pantalla. */
export function artworkSources(src?: string | null, videoId?: string | null): string[] {
  const sources = [src?.trim()]
  if (videoId && /^[\w-]{11}$/.test(videoId))
    sources.push(`https://i.ytimg.com/vi/${videoId}/mqdefault.jpg`)
  sources.push(PLACEHOLDER)
  return [...new Set(sources.filter((url): url is string => !!url))]
}

/**
 * La misma imagen con más resolución, de mejor a peor, para mostrarla a `pixels` de lado.
 * YouTube Music da las carátulas a 226 px, pero su servidor las entrega al tamaño que se pida.
 */
export function sharperSources(url: string, pixels: number): string[] {
  if (/googleusercontent\.com|ggpht\.com/.test(url)) {
    const size = pixels <= 544 ? 544 : pixels <= 720 ? 720 : 1200
    const sharper = url.replace(/=w\d+-h\d+/, `=w${size}-h${size}`).replace(/=s\d+/, `=s${size}`)
    return sharper === url ? [] : [sharper]
  }
  const video = /^(https:\/\/i\d*\.ytimg\.com\/vi)(?:_webp)?\/([\w-]{11})\//.exec(url)
  if (!video || /maxresdefault|hq720/.test(url)) return []
  return ['maxresdefault', 'hq720'].map((name) => `${video[1]}/${video[2]}/${name}.jpg`)
}
