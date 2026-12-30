<script setup lang="ts">
import { computed } from 'vue'
import { Lock, Headphones, Plus } from 'lucide-vue-next'
import type { RoomSummary } from './rooms.api'
import { roomGradient } from './useRoomActions'
import { useRoomStore } from './room.store'
import { useCoverTone } from '@/shared/lib/color'
import { isLetterboxed } from '@/shared/lib/youtube'
import ArtworkImage from '@/shared/ui/ArtworkImage.vue'

const props = defineProps<{ room?: RoomSummary; create?: boolean; fluid?: boolean }>()
const emit = defineEmits<{ open: [] }>()

const store = useRoomStore()
const isMine = computed(() => !!props.room && store.roomId === props.room.id && store.active)
const live = computed(() => (props.room?.listeners ?? 0) > 0 || !!props.room?.now_playing)
const tone = useCoverTone(() => props.room?.now_playing?.thumbnail)
const bg = computed(() => (props.room ? roomGradient(props.room.id) : undefined))
</script>

<template>
  <button v-if="create" class="rc rc--new" :class="{ fluid }" @click="emit('open')">
    <span class="cover"><span class="plus"><Plus :size="26" /></span></span>
    <span class="info">
      <span class="np">Crear sala</span>
      <span class="ls">Escuchen juntos</span>
    </span>
  </button>

  <button v-else-if="room" class="rc" :class="{ fluid, mine: isMine, tinted: !!tone }" :style="{ '--tone': tone }" @click="emit('open')">
    <span class="cover" :style="{ background: bg }">
      <ArtworkImage
        v-if="room.now_playing"
        class="cover-img"
        :class="{ lb: isLetterboxed(room.now_playing.thumbnail) }"
        :src="room.now_playing.thumbnail"
        :video-id="room.now_playing.id"
        alt=""
      />
      <span class="shade" />
      <span class="badges">
        <span v-if="isMine" class="badge badge--mine"><span class="live-dot green" /> Estás aquí</span>
        <span v-else-if="live" class="badge"><span class="live-dot" /> EN VIVO</span>
        <span v-if="room.requires_password" class="badge badge--icon" title="Privada"><Lock :size="12" /></span>
      </span>
      <span class="cover-name">{{ room.name }}</span>
    </span>
    <span class="info">
      <span v-if="room.now_playing" class="np">{{ room.now_playing.title }}</span>
      <span v-else class="np muted">{{ room.requires_password ? 'Sala privada' : 'Sin música ahora' }}</span>
      <span class="ls"><Headphones :size="12" /> {{ room.listeners }} {{ room.listeners === 1 ? 'oyente' : 'oyentes' }}</span>
    </span>
  </button>
</template>

<style scoped>
.rc {
  --w: 156px;
  flex: 0 0 auto;
  width: var(--w);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  text-align: left;
}
.rc.fluid {
  width: 100%;
}
.rc:active {
  transform: scale(0.98);
}
.cover {
  position: relative;
  display: block;
  width: 100%;
  aspect-ratio: 1;
  border-radius: var(--radius-lg);
  overflow: hidden;
  border: 1px solid var(--border-strong);
  box-shadow: var(--shadow-cover);
}
.mine .cover {
  box-shadow:
    0 0 0 2px var(--accent),
    var(--shadow-1);
}
.cover-img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.4s var(--ease-out);
}
.shade {
  position: absolute;
  inset: 0;
  background: linear-gradient(to top, rgba(0, 0, 0, 0.84), rgba(0, 0, 0, 0.05) 65%);
}
/* Con música: el velo toma el color de la carátula */
.tinted .shade {
  background:
    linear-gradient(to top, rgba(0, 0, 0, 0.3), transparent 40%),
    linear-gradient(
      to top,
      var(--tone) 0 10%,
      color-mix(in srgb, var(--tone) 78%, transparent) 28%,
      color-mix(in srgb, var(--tone) 34%, transparent) 46%,
      transparent 70%
    );
}
.tinted:not(.mine) .cover {
  box-shadow: 0 16px 28px -14px color-mix(in srgb, var(--tone) 85%, transparent), var(--shadow-1);
}
.badges {
  position: absolute;
  top: 10px;
  left: 10px;
  right: 10px;
  display: flex;
  justify-content: space-between;
  gap: 6px;
}
.badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 22px;
  padding: 0 8px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.55);
  backdrop-filter: blur(10px);
  color: #fff;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.06em;
}
.badge--mine {
  letter-spacing: 0;
  font-size: 11px;
}
.badge--icon {
  margin-left: auto;
  width: 22px;
  padding: 0;
  justify-content: center;
}
.cover-name {
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: 10px;
  color: #fff;
  font-size: 17px;
  font-weight: 800;
  letter-spacing: -0.01em;
  line-height: 1.15;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  text-shadow: 0 2px 12px rgba(0, 0, 0, 0.4);
}
.info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding: 0 2px;
}
.np {
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.np.muted {
  color: var(--text-muted);
  font-weight: 500;
}
.ls {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--text-muted);
}

/* "Crear sala": misma forma y tamaño que las demás */
.rc--new .cover {
  display: grid;
  place-items: center;
  border: 1.5px dashed color-mix(in srgb, var(--accent) 45%, transparent);
  background: var(--grad-active);
  box-shadow: none;
  transition: border-color 0.2s, background 0.2s;
}
.rc--new:hover .cover {
  border-color: var(--accent);
}
@media (max-width: 639px) {
  .cover-name { font-size: 15px; }
}
.plus {
  display: grid;
  place-items: center;
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: var(--grad-accent);
  box-shadow: var(--shadow-accent);
  color: var(--accent-ink);
  transition: transform 0.25s var(--ease-spring);
}
@media (hover: hover) {
  .rc:hover .plus {
    transform: scale(1.1);
  }
  .rc:hover .cover-img {
    transform: scale(1.05);
  }
}
@media (min-width: 1024px) {
  .rc {
    --w: 196px;
  }
}
@media (min-width: 1800px) {
  .rc { --w: 232px; }
}
</style>
