<script setup lang="ts">
/**
 * Al abrir la app siempre se carga la última versión. Esto es para quien ya la tenía abierta
 * (o instalada, en segundo plano) cuando se publicó otra: avisa, sin cortar la música.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useDocumentVisibility, useIntervalFn } from '@vueuse/core'
import { RefreshCw, X } from 'lucide-vue-next'
import { usePlayerStore } from '@/features/player/player.store'
import { buildId } from './version'

const CHECK_EVERY_MS = 30 * 60 * 1000
const MIN_GAP_MS = 60 * 1000
const player = usePlayerStore()
const current = ref('')
const latest = ref('')
const dismissed = ref('')
const visible = computed(
  () => !!latest.value && latest.value !== current.value && latest.value !== dismissed.value && !player.isFullOpen,
)
let checkedAt = Date.now()

async function check(): Promise<void> {
  if (!current.value || document.hidden || Date.now() - checkedAt < MIN_GAP_MS) return
  checkedAt = Date.now()
  try {
    const response = await fetch('/', { cache: 'no-store' })
    if (response.ok) latest.value = buildId(await response.text()) || latest.value
  } catch {
    /* sin conexión: se mirará más tarde */
  }
}
onMounted(() => {
  current.value = buildId(document.documentElement.outerHTML) // vacío en desarrollo: no se comprueba
})
useIntervalFn(check, CHECK_EVERY_MS)
const visibility = useDocumentVisibility()
watch(visibility, (state) => { if (state === 'visible') void check() })

function reload(): void {
  window.location.reload()
}
</script>

<template>
  <Teleport to="body">
    <Transition name="update">
      <aside v-if="visible" class="update" role="status">
        <span class="badge"><RefreshCw :size="18" /></span>
        <span class="copy"><strong>Hay una versión nueva</strong><small>Tarda un segundo</small></span>
        <button class="btn btn--accent go" @click="reload">Actualizar</button>
        <button class="close" aria-label="Más tarde" @click="dismissed = latest"><X :size="17" /></button>
      </aside>
    </Transition>
  </Teleport>
</template>

<style scoped>
.update {
  position: fixed;
  z-index: 92;
  top: calc(env(safe-area-inset-top) + 14px);
  left: 14px;
  right: 14px;
  display: flex;
  align-items: center;
  gap: 12px;
  max-width: 400px;
  margin: 0 auto;
  padding: 10px 4px 10px 12px;
  border: 1px solid var(--border-strong);
  border-radius: 18px;
  background: var(--bg-elev);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
  color: var(--text);
}
.badge {
  flex: none;
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  border-radius: 12px;
  background: color-mix(in srgb, var(--accent) 18%, transparent);
  color: var(--accent);
}
.copy { flex: 1; min-width: 0; display: grid; gap: 1px; }
.copy strong { font-size: 14px; }
.copy small { color: var(--text-muted); font-size: 12px; }
.go { flex: none; height: 40px; padding: 0 14px; font-size: 13px; }
.close {
  flex: none;
  display: grid;
  place-items: center;
  width: 40px;
  height: 44px;
  border: 0;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
}
.update-enter-active, .update-leave-active { transition: opacity 0.25s ease, transform 0.3s ease; }
.update-enter-from, .update-leave-to { opacity: 0; transform: translateY(-14px); }
@media (min-width: 1024px) {
  .update { top: auto; left: auto; right: 24px; bottom: 112px; width: 400px; margin: 0; }
}
</style>
