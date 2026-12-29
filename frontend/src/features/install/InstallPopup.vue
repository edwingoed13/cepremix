<script setup lang="ts">
/** Invitación a instalar la app y hoja con los pasos de cada navegador. */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useOnline } from '@vueuse/core'
import { Download, ExternalLink, X } from 'lucide-vue-next'
import AppSheet from '@/shared/ui/AppSheet.vue'
import { usePlayerStore } from '@/features/player/player.store'
import { useInstallStore } from './install.store'

const store = useInstallStore()
const player = usePlayerStore()
const online = useOnline()
const due = ref(false) // unos segundos después de abrir, para no tapar la entrada
const visible = computed(() => due.value && store.shouldOffer && online.value && !player.isFullOpen && !store.guideOpen)
let timer: number | undefined
onMounted(() => { timer = window.setTimeout(() => { due.value = true }, 4000) })
onBeforeUnmount(() => window.clearTimeout(timer))

function closeGuide(): void {
  store.guideOpen = false
  store.snooze()
}
</script>

<template>
  <Teleport to="body">
    <Transition name="install">
      <aside v-if="visible" class="install" aria-label="Instalar CEPREMIX">
        <img src="/icon-192.png" alt="" width="46" height="46" />
        <div class="copy">
          <strong>Instala CEPREMIX</strong>
          <p>Ábrela como una app y escucha tu música guardada sin conexión.</p>
          <button class="btn btn--accent go" @click="store.install()">
            <Download :size="15" /> {{ store.canPrompt ? 'Instalar' : 'Cómo instalar' }}
          </button>
        </div>
        <button class="close" aria-label="Ahora no" @click="store.snooze()"><X :size="17" /></button>
      </aside>
    </Transition>
  </Teleport>
  <AppSheet :open="store.guideOpen" :title="store.guide.title" @close="closeGuide">
    <ol class="steps">
      <li v-for="step in store.guide.steps" :key="step">{{ step }}</li>
    </ol>
    <a v-if="store.guide.url" class="btn btn--accent done" :href="store.guide.url">
      <ExternalLink :size="16" /> Ir a la web
    </a>
    <button v-else class="btn btn--accent done" @click="closeGuide">Entendido</button>
  </AppSheet>
</template>

<style scoped>
.install {
  position: fixed;
  z-index: 90;
  top: calc(env(safe-area-inset-top) + 14px);
  left: 14px;
  right: 14px;
  display: flex;
  gap: 14px;
  max-width: 380px;
  margin: 0 auto;
  padding: 16px 48px 16px 16px;
  border: 1px solid var(--border-strong);
  border-radius: 20px;
  background:
    radial-gradient(circle at 0 0, color-mix(in srgb, var(--accent) 18%, transparent), transparent 60%),
    var(--bg-elev);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.08);
  color: var(--text);
}
.install img { flex: none; align-self: flex-start; width: 46px; height: 46px; border-radius: 13px; }
.copy strong { font-size: 15px; font-weight: 750; letter-spacing: -0.01em; }
.copy p { margin: 3px 0 0; color: var(--text-muted); font-size: 13px; line-height: 1.45; }
.go { height: 40px; margin-top: 12px; padding: 0 16px; font-size: 13px; }
.close {
  position: absolute;
  top: 4px;
  right: 4px;
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
}
.close:hover { color: var(--text); }
.steps { display: grid; gap: 14px; margin: 4px 0 22px; padding: 0; list-style: none; counter-reset: step; }
.steps li { display: flex; gap: 12px; align-items: flex-start; font-size: 15px; line-height: 1.5; counter-increment: step; }
.steps li::before {
  content: counter(step);
  flex: none;
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: color-mix(in srgb, var(--accent) 18%, transparent);
  color: var(--accent);
  font-size: 13px;
  font-weight: 800;
}
.done { width: 100%; height: 48px; justify-content: center; text-decoration: none; }
.install-enter-active { transition: opacity 0.3s ease, transform 0.45s var(--ease-spring); }
.install-leave-active { transition: opacity 0.2s ease, transform 0.2s ease; }
.install-enter-from, .install-leave-to { opacity: 0; transform: translateY(-16px) scale(0.95); }
@media (min-width: 1024px) {
  .install { top: auto; left: auto; right: 24px; bottom: 112px; margin: 0; }
  .install-enter-from, .install-leave-to { transform: translateY(16px) scale(0.95); }
}
</style>
