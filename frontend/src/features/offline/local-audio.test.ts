import 'fake-indexeddb/auto'
import { beforeEach, describe, expect, it } from 'vitest'
import { deleteLocalAudio, downloadedBytes, getLocalAudio, listLocalTracks, markLocalPlayed, saveLocalAudio, saveTrackAudio, storedIds, trimDownloads } from './local-audio'

beforeEach(async () => {
  await new Promise<void>((resolve, reject) => {
    const request = indexedDB.deleteDatabase('cepremix-local-audio')
    request.onsuccess = () => resolve()
    request.onerror = () => reject(request.error)
  })
})

describe('archivos de audio sin conexión', () => {
  it('guarda el archivo completo, lo lista y lo borra', async () => {
    const track = await saveLocalAudio(new File(['audio-test'], 'mi canción.mp3', { type: 'audio/mpeg' }))
    expect(track.id).toMatch(/^local:/)
    expect(track.title).toBe('mi canción')
    expect((await getLocalAudio(track.id))?.size).toBe(10)
    expect((await listLocalTracks()).map((item) => item.id)).toContain(track.id)

    await markLocalPlayed(track.id)
    await deleteLocalAudio(track.id)
    expect(await getLocalAudio(track.id)).toBeNull()
    expect(await listLocalTracks()).toEqual([])
  })

  it('rechaza archivos que no son audio', async () => {
    await expect(saveLocalAudio(new File(['texto'], 'nota.txt', { type: 'text/plain' })))
      .rejects.toThrow('archivo de audio')
  })
})

describe('canciones descargadas', () => {
  const track = (id: string) => ({ id, title: id, artist: 'X', durationSec: 10, thumbnail: '' })

  it('conserva el id original y libera primero lo menos escuchado, nunca lo descargado a mano', async () => {
    await saveTrackAudio(track('manual00001'), new Blob(['12345']), true)
    await saveTrackAudio(track('antigua0001'), new Blob(['12345']))
    await new Promise((resolve) => setTimeout(resolve, 5))
    await saveTrackAudio(track('reciente001'), new Blob(['12345']))
    expect(await downloadedBytes()).toBe(15)

    await trimDownloads(10)
    expect((await listLocalTracks()).map((item) => item.id).sort()).toEqual(['manual00001', 'reciente001'])
    expect(storedIds.has('antigua0001')).toBe(false)
    expect((await getLocalAudio('reciente001'))?.size).toBe(5)
  })
})
