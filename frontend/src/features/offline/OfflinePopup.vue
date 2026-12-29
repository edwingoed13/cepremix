<script setup lang="ts">
/** Aviso flotante al perder o recuperar la conexión. */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useOnline } from '@vueuse/core'
import { Music2, Wifi, WifiOff, X } from 'lucide-vue-next'
import { usePlayerStore } from '@/features/player/player.store'
import { useOfflineStore } from './offline.store'

const OFFLINE_MS = 9000
const RESTORED_MS = 3500
const online = useOnline()
const offline = useOfflineStore()
const player = usePlayerStore()
const router = useRouter()
const visible = ref(false)
const count = computed(() => offline.tracks.length)
let timer: number | undefined

function show(ms: number): void {
  window.clearTimeout(timer)
  visible.value = true
  timer = window.setTimeout(() => { visible.value = false }, ms)
}
function openMusic(): void {
  visible.value = false
  player.closeFull()
  void router.push({ name: 'library', query: { tab: 'Sin conexión' } })
}
watch(online, (now) => show(now ? RESTORED_MS : OFFLINE_MS))
onMounted(() => { if (!online.value) show(OFFLINE_MS) })
onBeforeUnmount(() => window.clearTimeout(timer))
</script>

<template>
  <Teleport to="body">
    <Transition name="pop">
      <aside v-if="visible" class="pop" :class="{ back: online }" role="status">
        <span class="badge">
          <i v-if="!online" /><i v-if="!online" />
          <component :is="online ? Wifi : WifiOff" :size="20" />
        </span>
        <div class="copy">
          <strong>{{ online ? 'Conexión restablecida' : 'Estás sin conexión' }}</strong>
          <p>{{ online ? 'Ya puedes volver a buscar y entrar en las salas.' : 'Puedes seguir escuchando lo que tienes guardado. El resto vuelve solo al reconectar.' }}</p>
          <button v-if="!online && count" class="go" @click="openMusic">
            <Music2 :size="14" /> Ver mi música guardada · {{ count }}
          </button>
        </div>
        <button class="close" aria-label="Cerrar aviso" @click="visible = false"><X :size="16" /></button>
        <span :key="String(online)" class="time" :style="{ animationDuration: `${online ? RESTORED_MS : OFFLINE_MS}ms` }" />
      </aside>
    </Transition>
  </Teleport>
</template>

<style scoped>
.pop {
  --tone: #ffb454;
  position: fixed;
  z-index: 95;
  top: calc(env(safe-area-inset-top) + 14px);
  left: 14px;
  right: 14px;
  display: flex;
  gap: 14px;
  max-width: 380px;
  margin: 0 auto;
  padding: 16px 40px 18px 16px;
  overflow: hidden;
  border: 1px solid var(--border-strong);
  border-radius: 20px;
  background:
    radial-gradient(circle at 0 0, color-mix(in srgb, var(--tone) 20%, transparent), transparent 60%),
    var(--glass);
  backdrop-filter: blur(22px) saturate(1.5);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.08);
  color: var(--text);
}
.pop.back { --tone: var(--accent); }
.badge {
  position: relative;
  flex: none;
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  border-radius: 14px;
  background: color-mix(in srgb, var(--tone) 20%, transparent);
  color: var(--tone);
}
.badge i {
  position: absolute;
  inset: 0;
  border: 1.5px solid var(--tone);
  border-radius: inherit;
  opacity: 0;
  animation: ring 2.4s ease-out infinite;
}
.badge i + i { animation-delay: 1.2s; }
.copy strong { display: block; font-size: 15px; font-weight: 750; letter-spacing: -0.01em; }
.copy p { margin: 4px 0 0; color: var(--text-muted); font-size: 13px; line-height: 1.45; }
.go {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 12px;
  padding: 8px 13px;
  border: 0;
  border-radius: 999px;
  background: var(--text);
  color: var(--bg);
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}
.close {
  position: absolute;
  top: 10px;
  right: 10px;
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
}
.close:hover { background: var(--surface-3); color: var(--text); }
.time {
  position: absolute;
  left: 0;
  bottom: 0;
  width: 100%;
  height: 2px;
  background: var(--tone);
  transform-origin: left;
  animation: time linear forwards;
}
.pop-enter-active { transition: opacity 0.3s ease, transform 0.45s var(--ease-spring); }
.pop-leave-active { transition: opacity 0.2s ease, transform 0.2s ease; }
.pop-enter-from, .pop-leave-to { opacity: 0; transform: translateY(-16px) scale(0.95); }
@keyframes ring { 0% { opacity: 0.7; transform: scale(1); } 80%, 100% { opacity: 0; transform: scale(1.7); } }
@keyframes time { to { transform: scaleX(0); } }
@media (min-width: 1024px) {
  .pop { top: auto; left: auto; right: 24px; bottom: 112px; margin: 0; }
  .pop-enter-from, .pop-leave-to { transform: translateY(16px) scale(0.95); }
}
@media (prefers-reduced-motion: reduce) {
  .badge i { animation: none; }
}
</style>
