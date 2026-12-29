import type { PlaybackEngine, EngineEventMap, EngineHandler } from './PlaybackEngine'
import { getLocalAudio, isLocalTrack, storedIds } from '@/features/offline/local-audio'
import { canCaptureAudio, spectrumWanted } from './spectrum'

type CapturableAudio = HTMLAudioElement & { captureStream(): MediaStream }

/**
 * Motor de audio "real": reproduce con un <audio> apuntando a /audio/{id} (proxy del
 * backend con yt-dlp). Ventajas frente al iframe de YouTube:
 *  - Reproducción en segundo plano fiable (HTMLAudioElement).
 *  - Espectro REAL por FFT (Web Audio AnalyserNode), porque la fuente es del mismo origen.
 * Coste: el audio pasa por el servidor (extracción sujeta a límites de YouTube).
 */
export class HtmlAudioEngine implements PlaybackEngine {
  private audio: HTMLAudioElement
  private handlers: { [K in keyof EngineEventMap]?: Array<EngineHandler<K>> } = {}
  private ctx: AudioContext | null = null
  private analyser: AnalyserNode | null = null
  private pendingVolume = 80
  private objectUrl: string | null = null
  private loadSeq = 0
  private tap: { source: MediaStreamAudioSourceNode; track: MediaStreamTrack } | null = null
  private freq: Uint8Array<ArrayBuffer> | null = null

  constructor() {
    const audio = new Audio()
    audio.crossOrigin = 'anonymous' // permite el AnalyserNode aunque sea cross-origin
    audio.preload = 'auto'
    audio.addEventListener('play', () => this.emit('status', 'playing'))
    audio.addEventListener('playing', () => this.emit('status', 'playing'))
    audio.addEventListener('pause', () => {
      if (!audio.ended) this.emit('status', 'paused')
    })
    audio.addEventListener('waiting', () => this.emit('status', 'buffering'))
    audio.addEventListener('ended', () => {
      this.emit('status', 'ended')
      this.emit('ended', undefined)
    })
    audio.addEventListener('error', () => this.emit('error', 'Error al cargar el audio'))
    audio.addEventListener('timeupdate', () =>
      this.emit('time', {
        current: audio.currentTime,
        duration: isFinite(audio.duration) ? audio.duration : 0,
      }),
    )
    audio.addEventListener('loadedmetadata', () =>
      this.emit('time', {
        current: 0,
        duration: isFinite(audio.duration) ? audio.duration : 0,
      }),
    )
    audio.addEventListener('emptied', () => this.dropTap())
    audio.volume = this.pendingVolume / 100
    this.audio = audio
  }

  private dropTap(): void {
    this.tap?.source.disconnect()
    this.tap?.track.stop()
    this.tap = null
  }

  /** Construye el grafo Web Audio una sola vez (en la primera reproducción, tras gesto). */
  private ensureGraph(): void {
    if (this.ctx) return
    const Ctor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    this.ctx = new Ctor()
    // Best-effort: si el navegador interrumpe/suspende el contexto al cambiar de
    // pestaña, intentamos reanudarlo (mitiga, no garantiza, el corte de audio).
    this.ctx.addEventListener('statechange', () => {
      if (this.ctx && this.ctx.state !== 'running' && !this.audio.paused) void this.ctx.resume()
    })
    // Un contexto suspendido no analiza (y sin captureStream silencia el <audio>)
    document.addEventListener('pointerdown', () => {
      if (this.ctx?.state === 'suspended' && !this.audio.paused) void this.ctx.resume()
    })
    this.analyser = this.ctx.createAnalyser()
    this.analyser.fftSize = 4096 // resolución suficiente para separar los graves
    this.analyser.smoothingTimeConstant = 0.6
    this.analyser.minDecibels = -85
    this.analyser.maxDecibels = -18
    this.freq = new Uint8Array(this.analyser.frequencyBinCount)
    if (canCaptureAudio()) return // se escucha una copia: ver tapAudio()
    this.ctx.createMediaElementSource(this.audio).connect(this.analyser)
    this.analyser.connect(this.ctx.destination)
  }

  /**
   * Chrome/Android: analizar una copia del audio. El <audio> sigue saliendo directo al
   * altavoz, así que el espectro no puede cortarlo con la pantalla bloqueada.
   * Al cargar otra canción la copia anterior queda muda aunque diga "live": se descarta
   * en 'emptied' y aquí se pide otra.
   */
  private tapAudio(): void {
    if (this.tap || !this.ctx || !this.analyser || !canCaptureAudio()) return
    if (this.audio.paused || this.audio.readyState < HTMLMediaElement.HAVE_FUTURE_DATA) return
    const track = (this.audio as CapturableAudio).captureStream().getAudioTracks()[0]
    if (!track) return
    const source = this.ctx.createMediaStreamSource(new MediaStream([track]))
    source.connect(this.analyser)
    this.tap = { source, track }
  }

  getFrequencyData(): Uint8Array | null {
    if (!this.analyser || !this.freq || this.ctx?.state !== 'running') return null
    this.tapAudio()
    if (canCaptureAudio() && !this.tap) return null
    this.analyser.getByteFrequencyData(this.freq)
    return this.freq
  }

  get sampleRate(): number {
    return this.ctx?.sampleRate ?? 48000
  }

  /** Engancha el analizador al audio que ya está sonando (sin esperar al próximo play). */
  enableAnalyser(): void {
    this.ensureGraph()
    if (this.ctx && this.ctx.state !== 'running') void this.ctx.resume()
  }

  private emit<K extends keyof EngineEventMap>(event: K, payload: EngineEventMap[K]): void {
    const list = (this.handlers[event] ?? []) as Array<EngineHandler<K>>
    list.forEach((h) => h(payload))
  }

  on<K extends keyof EngineEventMap>(event: K, handler: EngineHandler<K>): void {
    const list = (this.handlers[event] ?? []) as Array<EngineHandler<K>>
    list.push(handler)
    this.handlers[event] = list as never
  }

  async load(videoId: string): Promise<void> {
    const seq = ++this.loadSeq
    this.emit('status', 'loading')
    // Guardada en el dispositivo: suena al instante y sin red
    const blob = storedIds.has(videoId) ? await getLocalAudio(videoId).catch(() => null) : null
    if (seq !== this.loadSeq) return
    if (!blob && isLocalTrack(videoId)) throw new Error('El archivo local ya no está disponible')
    if (blob) {
      const url = URL.createObjectURL(blob)
      if (this.objectUrl) URL.revokeObjectURL(this.objectUrl)
      this.objectUrl = url
      this.audio.src = url
    } else {
      if (this.objectUrl) URL.revokeObjectURL(this.objectUrl)
      this.objectUrl = null
      this.audio.src = `/audio/${videoId}`
    }
    this.audio.load()
  }

  /**
   * Carga el audio "en segundo plano" (sin reproducir) y resuelve cuando ya se puede
   * reproducir sin cortes. Lo usa el arranque en caliente: suena el iframe mientras
   * tanto y luego se pasa a este motor en el mismo segundo.
   */
  prepare(videoId: string, timeoutMs = 20000): Promise<void> {
    const a = this.audio
    return new Promise((resolve, reject) => {
      const finish = (ok: boolean): void => {
        a.removeEventListener('canplay', onReady)
        a.removeEventListener('error', onFail)
        window.clearTimeout(timer)
        if (ok) resolve()
        else reject(new Error('audio no disponible'))
      }
      const onReady = (): void => finish(true)
      const onFail = (): void => finish(false)
      a.addEventListener('canplay', onReady)
      a.addEventListener('error', onFail)
      const timer = window.setTimeout(() => finish(false), timeoutMs)
      void this.load(videoId)
    })
  }

  private beforePlay(): void {
    // Flag leído dinámicamente: activar "Espectro real" surte efecto en la siguiente
    // reproducción sin recargar. Solo entonces enrutamos por Web Audio (lo que puede
    // afectar el background); si no, el <audio> reproduce directo (background fiable).
    if (spectrumWanted()) {
      this.ensureGraph()
      if (this.ctx && this.ctx.state !== 'running') void this.ctx.resume()
    }
  }

  /** Intenta reproducir y dice si lo logró (sin emitir errores). Lo usa el relevo
   *  iframe -> <audio>: si el navegador lo bloquea (p. ej. iOS fuera de un toque),
   *  se sigue con el iframe en vez de cortar la música. */
  tryPlay(): Promise<boolean> {
    this.beforePlay()
    return this.audio.play().then(
      () => true,
      () => false,
    )
  }

  play(): void {
    this.beforePlay()
    void this.audio.play().catch((err: unknown) => {
      const name = (err as { name?: string } | null)?.name
      // AbortError: un load() nuevo interrumpió este play (cambio rápido de canción,
      // sincronización de sala). No es un fallo del motor.
      if (name === 'AbortError') return
      // NotAllowedError: el navegador exige un gesto (autoplay). El motor funciona:
      // en primer plano mostramos "pausado" para que el usuario toque play; en segundo
      // plano no emitimos nada (el player reintenta al volver a la app). Antes esto
      // contaba como error y cambiaba al iframe de YouTube, que SÍ se pausa en background.
      if (name === 'NotAllowedError') {
        if (!document.hidden) this.emit('status', 'paused')
        return
      }
      // Fuente no reproducible (p. ej. /audio respondió 502): el evento 'error' del
      // elemento ya dispara el fallback; aquí no duplicamos.
      if (name === 'NotSupportedError') return
      this.emit('error', 'Reproducción rechazada por el navegador')
    })
  }

  pause(): void {
    this.audio.pause()
  }

  seek(sec: number): void {
    this.audio.currentTime = sec
  }

  setVolume(volume: number): void {
    this.pendingVolume = volume
    this.audio.volume = Math.max(0, Math.min(1, volume / 100))
  }

  destroy(): void {
    ++this.loadSeq
    this.audio.pause()
    this.audio.removeAttribute('src')
    this.audio.load()
    if (this.objectUrl) URL.revokeObjectURL(this.objectUrl)
    this.objectUrl = null
    void this.ctx?.close()
  }
}
