<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Plus, Radio, ServerCrash, LogOut, Trash2 } from 'lucide-vue-next'
import RoomCard from '@/features/rooms/RoomCard.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import { deleteRoom, getOwnerToken, listRooms, type RoomSummary } from '@/features/rooms/rooms.api'
import { useRoomActions } from '@/features/rooms/useRoomActions'
import { useRoomStore } from '@/features/rooms/room.store'
import { useUiStore } from '@/shared/lib/ui.store'

const { openRoom, newRoom } = useRoomActions()
const room = useRoomStore()
const ui = useUiStore()
const { data: rooms, isError, isLoading, refetch } = useQuery({
  queryKey: ['rooms'],
  queryFn: listRooms,
  refetchInterval: 15_000,
})

const liveRooms = computed(() => (rooms.value ?? []).filter((r) => r.listeners > 0))
const quietRooms = computed(() => (rooms.value ?? []).filter((r) => r.listeners === 0))

function isActiveRoom(id: string): boolean {
  return room.roomId === id && room.active
}

function canDelete(id: string): boolean {
  return id !== 'default' && !!getOwnerToken(id)
}

function leaveRoom(): void {
  room.leave()
  ui.toast('Saliste de la sala')
}

async function removeRoom(item: RoomSummary): Promise<void> {
  const ok = await ui.confirmAction(`¿Eliminar la sala «${item.name}»?`, {
    message: 'Se desconectará a todos los oyentes y se perderá la cola.',
    confirmLabel: 'Eliminar sala',
    danger: true,
  })
  if (!ok) return
  try {
    await deleteRoom(item.id)
    if (room.roomId === item.id) room.leave()
    await refetch()
    ui.toast('Sala eliminada')
  } catch {
    ui.toast('No se pudo eliminar la sala')
  }
}
</script>

<template>
  <div class="page">
    <header class="head">
      <h1>Salas</h1>
      <p class="subtitle">Escucha en sincronía con tus amigos: una cola, el mismo segundo.</p>
    </header>

    <div class="actions">
      <button class="btn btn--accent" @click="newRoom()"><Plus :size="18" /> Crear sala</button>
    </div>

    <EmptyState
      v-if="isError"
      :icon="ServerCrash"
      title="No se pudieron cargar las salas"
      hint="¿Está corriendo el backend en :8000?"
    />

    <template v-else>
      <section v-if="isLoading" class="grid">
        <div v-for="n in 4" :key="n" class="skel sk" />
      </section>

      <section v-if="liveRooms.length">
        <div class="sec-head">
          <h2><span class="live-dot" /> En vivo ahora</h2>
        </div>
        <div class="grid">
          <article v-for="r in liveRooms" :key="r.id" class="room-cell">
            <RoomCard :room="r" fluid @open="openRoom(r)" />
            <div v-if="isActiveRoom(r.id) || canDelete(r.id)" class="room-tools">
              <button v-if="isActiveRoom(r.id)" @click="leaveRoom"><LogOut :size="14" /> Salir</button>
              <button v-if="canDelete(r.id)" class="danger" @click="removeRoom(r)"><Trash2 :size="14" /> Eliminar</button>
            </div>
          </article>
        </div>
      </section>

      <section v-if="quietRooms.length || !isLoading">
        <div class="sec-head">
          <h2>{{ liveRooms.length ? 'Otras salas' : 'Todas las salas' }}</h2>
        </div>
        <div class="grid">
          <article v-for="r in quietRooms" :key="r.id" class="room-cell">
            <RoomCard :room="r" fluid @open="openRoom(r)" />
            <div v-if="isActiveRoom(r.id) || canDelete(r.id)" class="room-tools">
              <button v-if="isActiveRoom(r.id)" @click="leaveRoom"><LogOut :size="14" /> Salir</button>
              <button v-if="canDelete(r.id)" class="danger" @click="removeRoom(r)"><Trash2 :size="14" /> Eliminar</button>
            </div>
          </article>
          <RoomCard create fluid @open="newRoom()" />
        </div>
      </section>

      <EmptyState
        v-if="!isLoading && !(rooms && rooms.length)"
        :icon="Radio"
        title="Aún no hay salas"
        hint="Crea la primera y comparte el enlace"
      />
    </template>
  </div>
</template>

<style scoped>
.actions {
  margin-top: var(--space-5);
}
.actions .btn { min-height: 44px; }
.sec-head h2 {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-5) var(--space-3);
}
.room-cell { min-width: 0; }
.room-tools { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 7px; }
.room-tools button { display: inline-flex; align-items: center; gap: 5px; min-height: 32px; padding: 0 9px; border: 1px solid var(--border); border-radius: 999px; background: var(--surface); color: var(--text); font-size: 12px; font-weight: 700; cursor: pointer; }
.room-tools button:hover { background: var(--surface-2); }
.room-tools .danger { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 35%, var(--border)); }
.sk {
  aspect-ratio: 1 / 1.25;
}
@media (min-width: 640px) {
  .grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (min-width: 1024px) {
  .grid {
    grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
    gap: var(--space-6) var(--space-5);
  }
}
</style>
