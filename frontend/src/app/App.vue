<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import { useMediaQuery, useOnline } from '@vueuse/core'
import { usePlayerStore } from '@/features/player/player.store'
import { useLibraryStore } from '@/features/library/library.store'
import BottomTabBar from '@/shared/ui/BottomTabBar.vue'
import Sidebar from '@/shared/ui/Sidebar.vue'
import MiniPlayer from '@/features/player/MiniPlayer.vue'
import FullPlayer from '@/features/player/FullPlayer.vue'
import DesktopPlayerBar from '@/features/player/DesktopPlayerBar.vue'
import NowPanel from '@/features/player/NowPanel.vue'
import { panelFits, panelWanted } from '@/features/player/now-panel'
import AppToast from '@/shared/ui/AppToast.vue'
import PromptSheet from '@/shared/ui/PromptSheet.vue'
import AddToPlaylistSheet from '@/features/library/AddToPlaylistSheet.vue'
import OfflineBanner from '@/features/offline/OfflineBanner.vue'
import OfflinePopup from '@/features/offline/OfflinePopup.vue'
import InstallPopup from '@/features/install/InstallPopup.vue'
import UpdatePopup from '@/features/update/UpdatePopup.vue'
import OfflinePage from '@/features/offline/OfflinePage.vue'
import { useAmbientColor } from '@/features/player/ambient'
import { usePrepareCanvas } from '@/features/player/canvas'
import { hideSplash } from '@/shared/lib/splash'

const player = usePlayerStore()
useLibraryStore() // activa el seguimiento de historial desde el arranque
useAmbientColor() // tiñe la UI con el color de la carátula que suena
usePrepareCanvas() // el servidor va preparando el video de fondo mientras suena
const isDesktop = useMediaQuery('(min-width: 1024px)')
const route = useRoute()
const router = useRouter()
// Hasta que el router resuelve la primera página (y comprueba la sesión) la ruta aún
// no existe: sin esto se pintaba el sidebar un instante antes de saltar al login.
const ready = ref(false)
const isLoginPage = computed(() => route.name === 'login' || route.name === 'access-register')
const online = useOnline()
// Pantallas que no tienen nada que mostrar sin servidor: en su lugar, la música descargada
const ONLINE_ONLY = new Set(['home', 'search', 'rooms', 'room', 'album', 'access-create-room'])
const showOffline = computed(() => !online.value && ONLINE_ONLY.has(String(route.name)))
const showChrome = computed(() => ready.value && !isLoginPage.value)
const showPanel = computed(() => isDesktop.value && showChrome.value && !!player.current && panelFits.value && panelWanted.value)
onMounted(() => {
  player.init('yt-player')
  void router.isReady().finally(() => {
    ready.value = true
    hideSplash()
  })
})

// En desktop el scroll vive en el panel de contenido, no en window:
// volver arriba al cambiar de página (el scrollBehavior del router solo mueve window).
const contentEl = ref<HTMLElement | null>(null)
watch(
  () => route.path,
  () => contentEl.value?.scrollTo({ top: 0 }),
)
</script>

<template>
  <!-- data-engine: motor de audio activo (diagnóstico y pruebas automáticas) -->
  <div :class="[!ready || isLoginPage ? 'shell-login' : isDesktop ? 'shell-d' : 'shell-m', { 'with-panel': showPanel }]" :data-engine="player.engineName">
    <!-- Navegación desktop -->
    <Sidebar v-if="isDesktop && showChrome" class="g-sidebar" />

    <main ref="contentEl" class="content" :class="{ 'g-content': isDesktop && showChrome, 'has-mini': !!player.current && showChrome }">
      <OfflineBanner v-if="ready && !showOffline" />
      <RouterView v-slot="{ Component, route }">
        <Transition name="page" mode="out-in">
          <OfflinePage v-if="showOffline" key="offline" />
          <component :is="Component" v-else :key="route.name === 'room' ? 'room' : route.fullPath.split('?')[0]" />
        </Transition>
      </RouterView>
    </main>

    <!-- Con el reproductor ampliado abierto sobra: dibujaría la letra dos veces -->
    <div v-if="showPanel" class="g-panel"><NowPanel v-if="!player.isFullOpen" /></div>

    <!-- Reproductor ampliado (ambos layouts) -->
    <Transition name="slide-up">
      <FullPlayer v-if="showChrome && player.isFullOpen" />
    </Transition>

    <!-- Chrome móvil -->
    <MiniPlayer v-if="showChrome && !isDesktop && player.current && !player.isFullOpen" />
    <BottomTabBar v-if="showChrome && !isDesktop" />

    <!-- Chrome desktop -->
    <DesktopPlayerBar v-if="showChrome && isDesktop && player.current" class="g-bar" />

    <!-- Hosts globales de UI -->
    <AppToast />
    <OfflinePopup v-if="ready" />
    <InstallPopup v-if="ready" />
    <UpdatePopup v-if="ready" />
    <PromptSheet />
    <AddToPlaylistSheet />

    <!-- Motor de audio (YouTube IFrame): persistente y fuera del flujo visual -->
    <div class="yt-host" aria-hidden="true"><div id="yt-player"></div></div>
  </div>
</template>

<style scoped>
/* ---- Layout móvil (mobile-first) ---- */
.shell-m {
  min-height: 100dvh;
  overflow-x: clip; /* nada puede desplazar la app hacia un lado */
}
.shell-login {
  height: 100dvh;
  min-height: 100dvh;
  overflow-y: auto;
}
.shell-login .content {
  width: 100%;
  min-height: 100dvh;
}
.shell-m .content {
  min-height: 100dvh;
  /* Espacio para tab bar + safe-area (notch/gestos iOS) */
  padding-bottom: calc(var(--tabbar-h) + env(safe-area-inset-bottom) + var(--space-4));
}
.shell-m .content.has-mini {
  /* ...y para el mini-player flotante */
  padding-bottom: calc(var(--tabbar-h) + var(--mini-h) + env(safe-area-inset-bottom) + var(--space-4));
}

/* ---- Layout desktop: sidebar | contenido, con barra inferior full-width ---- */
.shell-d {
  display: grid;
  grid-template-columns: 248px 1fr;
  grid-template-rows: 1fr auto;
  grid-template-areas:
    'sidebar content'
    'bar bar';
  height: 100dvh;
  overflow: hidden;
}
/* Monitores anchos: tercera columna con lo que suena */
.shell-d.with-panel {
  --panel: clamp(430px, 23vw, 640px);
  grid-template-columns: 248px minmax(0, 1fr) var(--panel);
  grid-template-areas:
    'sidebar content panel'
    'bar bar bar';
}
.g-panel {
  grid-area: panel;
  display: grid;
  min-width: 0;
  min-height: 0;
}
.g-sidebar {
  grid-area: sidebar;
  min-height: 0;
}
.g-content {
  grid-area: content;
  overflow-y: auto;
  min-height: 0;
  /* Panel redondeado sobre fondo negro (Spotify) */
  margin: var(--space-2);
  border-radius: var(--radius);
  background: var(--content-bg);
  box-shadow: var(--shadow-card);
  --page-bg: var(--bg-elev);
  isolation: isolate;
}
.g-bar {
  grid-area: bar;
}

.yt-host {
  position: fixed;
  bottom: 0;
  left: 0;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
  overflow: hidden;
}
.slide-up-enter-active,
.slide-up-leave-active {
  transition: transform 0.28s ease;
}
.slide-up-enter-from,
.slide-up-leave-to {
  transform: translateY(100%);
}
</style>
