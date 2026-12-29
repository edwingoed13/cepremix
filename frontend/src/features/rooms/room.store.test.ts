import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useRoomStore } from './room.store'

vi.mock('@/features/player/player.store', () => ({
  usePlayerStore: () => ({
    isPlaying: false,
    duration: 0,
    setRemote: vi.fn(),
    pauseLocal: vi.fn(),
    syncTo: vi.fn(),
    prefetch: vi.fn(),
    resumeLocal: vi.fn(),
  }),
}))
vi.mock('@/features/auth/auth.store', () => ({
  useAuthStore: () => ({ uid: 'qa-user', token: null }),
}))
vi.mock('@/shared/lib/ui.store', () => ({
  useUiStore: () => ({ toast: vi.fn() }),
}))
vi.mock('./rooms.api', () => ({
  deleteRoom: vi.fn(),
  getOwnerToken: () => null,
}))
vi.mock('@/shared/lib/api', () => ({ apiFetch: vi.fn() }))

class FakeWebSocket {
  static OPEN = 1
  static instances: FakeWebSocket[] = []
  url: string
  readyState = 0
  sent: string[] = []
  onopen: (() => void) | null = null
  onmessage: ((event: { data: string }) => void) | null = null
  onclose: ((event: { code: number }) => void) | null = null

  constructor(url: string) {
    this.url = url
    FakeWebSocket.instances.push(this)
  }

  send(message: string) { this.sent.push(message) }
  open() { this.readyState = 1; this.onopen?.() }
  receive(message: unknown) { this.onmessage?.({ data: JSON.stringify(message) }) }
  close() { this.drop(1000) }
  drop(code: number) { this.readyState = 3; this.onclose?.({ code }) }
}

beforeEach(() => {
  vi.useFakeTimers()
  FakeWebSocket.instances = []
  const values = new Map<string, string>()
  vi.stubGlobal('WebSocket', FakeWebSocket)
  vi.stubGlobal('location', { protocol: 'http:', host: 'localhost:5173' })
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
  })
  vi.stubGlobal('document', { hidden: false, addEventListener: vi.fn() })
  vi.stubGlobal('window', { setTimeout, setInterval, addEventListener: vi.fn() })
  setActivePinia(createPinia())
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('room WebSocket lifecycle', () => {
  it('reconecta, pide el estado y envía las altas pendientes', () => {
    const room = useRoomStore()
    room.connect('abc123')
    const first = FakeWebSocket.instances[0]!
    first.open()
    expect(room.status).toBe('live')
    first.drop(1006)
    expect(room.status).toBe('reconnecting')

    room.enqueue({ id: 'qa000000001', title: 'Prueba' })
    vi.advanceTimersByTime(1500)
    const second = FakeWebSocket.instances[1]!
    second.open()
    expect(room.status).toBe('live')
    expect(second.sent.map((message) => JSON.parse(message).type)).toEqual(['state:get', 'queue:add'])
  })

  it('detecta una conexión que deja de responder al heartbeat', () => {
    const room = useRoomStore()
    room.connect('abc123')
    const first = FakeWebSocket.instances[0]!
    first.open()
    vi.advanceTimersByTime(15_000)
    expect(JSON.parse(first.sent.at(-1)!).type).toBe('heartbeat:ping')
    vi.advanceTimersByTime(20_000)
    expect(room.status).toBe('reconnecting')
    vi.advanceTimersByTime(1500)
    expect(FakeWebSocket.instances).toHaveLength(2)
  })

  it('mantiene la conexión con pong y no reenvía controles caducados', () => {
    const room = useRoomStore()
    room.connect('abc123')
    const first = FakeWebSocket.instances[0]!
    first.open()
    vi.advanceTimersByTime(15_000)
    first.receive({ type: 'heartbeat:pong', data: {} })
    vi.advanceTimersByTime(15_000)
    first.receive({ type: 'heartbeat:pong', data: {} })
    expect(room.status).toBe('live')

    first.drop(1006)
    room.pause()
    room.play()
    room.seek(40)
    room.next()
    vi.advanceTimersByTime(1500)
    const second = FakeWebSocket.instances[1]!
    second.open()
    expect(second.sent.map((message) => JSON.parse(message).type)).toEqual(['state:get'])
  })

  it('limita las altas pendientes y reinicia un handshake atascado', () => {
    const room = useRoomStore()
    room.connect('abc123')
    const first = FakeWebSocket.instances[0]!
    vi.advanceTimersByTime(15_000)
    expect(room.status).toBe('reconnecting')
    expect(first.readyState).toBe(3)
    for (let i = 0; i < 30; i++) room.enqueue({ id: `song${i}` })
    vi.advanceTimersByTime(1500)
    const second = FakeWebSocket.instances[1]!
    second.open()
    expect(second.sent).toHaveLength(26)
  })

  it('no reintenta cierres finales de sala inexistente o acceso denegado', () => {
    for (const [code, expected] of [[4404, 'not_found'], [4403, 'denied']] as const) {
      setActivePinia(createPinia())
      const room = useRoomStore()
      room.connect(`room-${code}`)
      FakeWebSocket.instances.at(-1)!.drop(code)
      expect(room.status).toBe(expected)
      const count = FakeWebSocket.instances.length
      vi.advanceTimersByTime(30_000)
      expect(FakeWebSocket.instances).toHaveLength(count)
    }
  })

  it('salir cancela la reconexión y no deja que el socket anterior regrese', () => {
    const room = useRoomStore()
    room.connect('abc123')
    const socket = FakeWebSocket.instances[0]!
    socket.drop(1006)
    room.leave()
    vi.advanceTimersByTime(30_000)
    expect(room.status).toBe('idle')
    expect(FakeWebSocket.instances).toHaveLength(1)
  })

  it('actualiza la duración visible cuando el servidor la corrige', () => {
    const room = useRoomStore()
    room.connect('abc123')
    const socket = FakeWebSocket.instances[0]!
    socket.open()
    socket.receive({
      type: 'state',
      data: { playing: true, position: 0, duration: 180,
        current: { id: 'qa000000001', title: 'Prueba', seconds: 180 } },
    })
    expect(room.current?.durationSec).toBe(180)
    socket.receive({
      type: 'state',
      data: { playing: true, position: 1, duration: 120,
        current: { id: 'qa000000001', title: 'Prueba', seconds: 120 } },
    })
    expect(room.current?.durationSec).toBe(120)
  })
})
