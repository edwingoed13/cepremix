import { reactive } from 'vue'
import type { Track } from '@/entities/track'

const DB_NAME = 'cepremix-local-audio'
const DB_VERSION = 1
const LOCAL_PREFIX = 'local:'

interface LocalRecord extends Track {
  addedAt: number
  lastPlayedAt?: number
  /** Tamaño en bytes (solo canciones descargadas). */
  size?: number
  /** Descargada a mano: no se borra sola para liberar espacio. */
  pinned?: boolean
}

/** Ids con audio guardado en este dispositivo (archivos propios y canciones descargadas). */
export const storedIds = reactive(new Set<string>())

export function isLocalTrack(id: string): boolean {
  return id.startsWith(LOCAL_PREFIX)
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION)
    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains('tracks')) db.createObjectStore('tracks', { keyPath: 'id' })
      if (!db.objectStoreNames.contains('files')) db.createObjectStore('files')
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

function inTransaction<T>(
  db: IDBDatabase,
  stores: string[],
  mode: IDBTransactionMode,
  run: (tx: IDBTransaction) => IDBRequest<T> | void,
): Promise<T | undefined> {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(stores, mode)
    let result: T | undefined
    tx.oncomplete = () => resolve(result)
    tx.onerror = () => reject(tx.error)
    tx.onabort = () => reject(tx.error)
    const request = run(tx)
    if (request) request.onsuccess = () => { result = request.result }
  })
}

export async function listLocalTracks(): Promise<Track[]> {
  const db = await openDb()
  try {
    const rows = await inTransaction<LocalRecord[]>(db, ['tracks'], 'readonly',
      (tx) => tx.objectStore('tracks').getAll())
    storedIds.clear()
    rows?.forEach((row) => storedIds.add(row.id))
    return (rows ?? []).sort((a, b) => (b.lastPlayedAt ?? b.addedAt) - (a.lastPlayedAt ?? a.addedAt))
      .map(({ id, title, artist, durationSec, thumbnail }) => ({ id, title, artist, durationSec, thumbnail }))
  } finally {
    db.close()
  }
}

export async function getLocalAudio(id: string): Promise<Blob | null> {
  const db = await openDb()
  try {
    return (await inTransaction<Blob>(db, ['files'], 'readonly',
      (tx) => tx.objectStore('files').get(id))) ?? null
  } finally {
    db.close()
  }
}

export async function saveLocalAudio(file: File): Promise<Track> {
  if (!file.type.startsWith('audio/') && !/\.(mp3|m4a|aac|ogg|opus|wav|flac|webm)$/i.test(file.name)) {
    throw new Error('Selecciona un archivo de audio')
  }
  const title = file.name.replace(/\.[^.]+$/, '').trim() || 'Audio local'
  const track: LocalRecord = {
    id: LOCAL_PREFIX + crypto.randomUUID(),
    title,
    artist: 'Tu dispositivo',
    durationSec: 0,
    thumbnail: '/icon.svg',
    addedAt: Date.now(),
  }
  const db = await openDb()
  try {
    await inTransaction(db, ['tracks', 'files'], 'readwrite', (tx) => {
      tx.objectStore('tracks').put(track)
      tx.objectStore('files').put(file, track.id)
    })
    storedIds.add(track.id)
    return track
  } finally {
    db.close()
  }
}

/** Guarda una canción ya escuchada o descargada, con su id original. */
export async function saveTrackAudio(track: Track, audio: Blob, pinned = false): Promise<void> {
  const { id, title, artist, durationSec, thumbnail } = track
  const now = Date.now()
  const record: LocalRecord = {
    id, title, artist, durationSec, thumbnail, addedAt: now, lastPlayedAt: now, size: audio.size, pinned,
  }
  const db = await openDb()
  try {
    await inTransaction(db, ['tracks', 'files'], 'readwrite', (tx) => {
      tx.objectStore('tracks').put(record)
      tx.objectStore('files').put(audio, id)
    })
    storedIds.add(id)
  } finally {
    db.close()
  }
}

/** Marca una canción guardada automáticamente como descargada por el usuario. */
export async function pinTrack(id: string): Promise<void> {
  await updateRecord(id, { pinned: true })
}

async function allRecords(): Promise<LocalRecord[]> {
  const db = await openDb()
  try {
    return (await inTransaction<LocalRecord[]>(db, ['tracks'], 'readonly',
      (tx) => tx.objectStore('tracks').getAll())) ?? []
  } finally {
    db.close()
  }
}

/** Bytes que ocupan las canciones descargadas (sin contar los archivos propios). */
export async function downloadedBytes(): Promise<number> {
  return (await allRecords()).reduce((sum, row) => sum + (isLocalTrack(row.id) ? 0 : row.size ?? 0), 0)
}

/** Libera espacio borrando lo menos escuchado. Respeta archivos propios y descargas manuales. */
export async function trimDownloads(maxBytes: number, keepId?: string): Promise<void> {
  const rows = (await allRecords()).filter((row) => !isLocalTrack(row.id))
  let total = rows.reduce((sum, row) => sum + (row.size ?? 0), 0)
  const removable = rows.filter((row) => !row.pinned && row.id !== keepId)
    .sort((a, b) => (a.lastPlayedAt ?? a.addedAt) - (b.lastPlayedAt ?? b.addedAt))
  for (const row of removable) {
    if (total <= maxBytes) break
    await deleteLocalAudio(row.id)
    total -= row.size ?? 0
  }
}

export async function deleteLocalAudio(id: string): Promise<void> {
  const db = await openDb()
  try {
    await inTransaction(db, ['tracks', 'files'], 'readwrite', (tx) => {
      tx.objectStore('tracks').delete(id)
      tx.objectStore('files').delete(id)
    })
    storedIds.delete(id)
  } finally {
    db.close()
  }
}

export async function markLocalPlayed(id: string): Promise<void> {
  await updateRecord(id, { lastPlayedAt: Date.now() })
}

async function updateRecord(id: string, patch: Partial<LocalRecord>): Promise<void> {
  const db = await openDb()
  try {
    await inTransaction(db, ['tracks'], 'readwrite', (tx) => {
      const store = tx.objectStore('tracks')
      const request = store.get(id)
      request.onsuccess = () => {
        const track = request.result as LocalRecord | undefined
        if (track) store.put({ ...track, ...patch })
      }
    })
  } finally {
    db.close()
  }
}
