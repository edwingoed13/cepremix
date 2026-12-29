import { computed, type ComputedRef, type Ref } from 'vue'
import type { Track } from '@/entities/track'
import { useLibraryStore } from '@/features/library/library.store'
import { useOfflineStore } from '@/features/offline/offline.store'
import { isLocalTrack } from '@/features/offline/local-audio'
import { buildIndex, searchIndex } from './personal'

/** Canciones propias que coinciden con `query`. `shared`: para una sala, sin archivos del dispositivo. */
export function usePersonalSearch(query: Ref<string>, shared: () => boolean, limit = 5): ComputedRef<Track[]> {
  const lib = useLibraryStore()
  const offline = useOfflineStore()
  // Solo se rehace si cambia la música guardada, no en cada tecla
  const index = computed(() => {
    const entries = buildIndex([
      lib.history, lib.favorites, offline.tracks, ...lib.playlists.map((p) => p.tracks), lib.older,
    ])
    return shared() ? entries.filter((e) => !isLocalTrack(e.track.id)) : entries
  })
  return computed(() => (query.value.trim().length < 2 ? [] : searchIndex(index.value, query.value, limit)))
}
