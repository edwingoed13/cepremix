<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Sun,
  Moon,
  BarChart3,
  Clapperboard,
  Heart,
  Clock,
  ListMusic,
  ChevronRight,
  Smartphone,
  LogIn,
  LogOut,
  Cloud,
  Pencil,
  UserRound,
  Headphones,
  Music2,
  Disc3,
  Sparkles,
  ArrowDownCircle,
  Trash2,
  Download,
} from 'lucide-vue-next'
import { RouterLink, useRouter } from 'vue-router'
import { theme, toggleTheme } from '@/shared/lib/theme'
import { useUiStore } from '@/shared/lib/ui.store'
import { usePlayerStore } from '@/features/player/player.store'
import { useLibraryStore } from '@/features/library/library.store'
import { useAuthStore } from '@/features/auth/auth.store'
import { canvasHeld, canvasOn } from '@/features/player/canvas'
import { useOfflineStore } from '@/features/offline/offline.store'
import { useInstallStore } from '@/features/install/install.store'
import UserAvatar from '@/shared/ui/UserAvatar.vue'

const ui = useUiStore()
const player = usePlayerStore()
const lib = useLibraryStore()
const auth = useAuthStore()
const installer = useInstallStore()
const router = useRouter()

const realSpectrum = computed(() => player.spectrumEnabled)
function toggleSpectrum(): void {
  player.setSpectrumEnabled(!realSpectrum.value)
  ui.toast(realSpectrum.value ? 'El espectro seguirá la música' : 'Espectro decorativo')
}

const offline = useOfflineStore()
const usedMb = computed(() => Math.round(offline.usedBytes / 1024 / 1024))
async function clearDownloads(): Promise<void> {
  if (!offline.downloads.length) return
  const ok = await ui.confirmAction('¿Eliminar todas las descargas?', {
    message: 'Tus archivos propios, favoritos y playlists se conservan.',
    confirmLabel: 'Eliminar',
    danger: true,
  })
  if (!ok) return
  await offline.clearDownloads()
  ui.toast('Descargas eliminadas')
}

const editing = ref(false)
const saving = ref(false)
const profileName = ref('')
const profileStyle = ref('initials')
const avatars = [
  { id: 'initials', label: 'Iniciales', icon: UserRound },
  { id: 'headphones', label: 'Audífonos', icon: Headphones },
  { id: 'music', label: 'Música', icon: Music2 },
  { id: 'disc', label: 'Disco', icon: Disc3 },
  { id: 'star', label: 'Estrella', icon: Sparkles },
]
watch(() => auth.user, (user) => {
  if (editing.value) return
  profileName.value = user?.display_name ?? ''
  profileStyle.value = user?.avatar_style ?? 'initials'
}, { immediate: true })

async function saveProfile(): Promise<void> {
  if (saving.value) return
  saving.value = true
  try {
    await auth.updateProfile(profileName.value.trim(), profileStyle.value)
    editing.value = false
    ui.toast('Perfil actualizado')
  } catch (error) {
    ui.toast(error instanceof Error ? error.message : 'No se pudo guardar el perfil')
  } finally {
    saving.value = false
  }
}

async function logout(): Promise<void> {
  const ok = await ui.confirmAction('¿Cerrar sesión?', {
    message: 'Tu biblioteca queda guardada en tu cuenta. Tendrás que iniciar sesión de nuevo para volver a entrar.',
    confirmLabel: 'Cerrar sesión',
  })
  if (!ok) return
  await lib.flush() // que no se pierda nada pendiente de subir
  await auth.logout()
  ui.toast('Sesión cerrada')
  await router.replace({ name: 'login' })
}
</script>

<template>
  <div class="page">
    <header class="profile">
      <UserAvatar :uid="auth.uid" :name="auth.displayName" :avatar-style="auth.user?.avatar_style" :size="76" />
      <div>
        <p class="kicker">PERFIL</p>
        <h1 class="large-title">{{ auth.displayName }}</h1>
        <p v-if="auth.user" class="subtitle sync">
          <Cloud :size="14" /> @{{ auth.user.username }} · biblioteca guardada en tu cuenta
        </p>
        <p v-else class="subtitle">Sin cuenta · tu biblioteca solo está en este dispositivo</p>
      </div>
    </header>

    <div class="account">
      <button v-if="!auth.user" class="btn btn--accent" @click="router.push('/login')">
        <LogIn :size="16" /> Iniciar sesión o crear cuenta
      </button>
      <template v-else>
        <button class="btn" @click="editing = !editing"><Pencil :size="16" /> {{ editing ? 'Cancelar' : 'Editar perfil' }}</button>
        <button class="btn" @click="logout"><LogOut :size="16" /> Cerrar sesión</button>
      </template>
    </div>

    <form v-if="auth.user && editing" class="profile-editor" @submit.prevent="saveProfile">
      <label class="editor-label" for="profile-name">Nombre visible</label>
      <div class="field"><input id="profile-name" v-model="profileName" maxlength="40" minlength="2" required /></div>
      <span class="editor-label">Elige un avatar</span>
      <div class="avatar-options" role="group" aria-label="Elegir avatar">
        <button v-for="option in avatars" :key="option.id" type="button" class="avatar-option" :class="{ selected: profileStyle === option.id }" :aria-label="option.label" :aria-pressed="profileStyle === option.id" @click="profileStyle = option.id">
          <UserAvatar :uid="auth.uid" :name="profileName || auth.displayName" :avatar-style="option.id" :size="48" />
          <span>{{ option.label }}</span>
        </button>
      </div>
      <button class="btn btn--accent" type="submit" :disabled="saving">{{ saving ? 'Guardando…' : 'Guardar perfil' }}</button>
    </form>

    <div class="stats">
      <RouterLink to="/library?tab=Favoritos" class="stat">
        <Heart :size="18" /><strong>{{ lib.favorites.length }}</strong><span>Favoritos</span>
      </RouterLink>
      <RouterLink to="/library" class="stat">
        <ListMusic :size="18" /><strong>{{ lib.playlists.length }}</strong><span>Playlists</span>
      </RouterLink>
      <RouterLink to="/library?tab=Historial" class="stat">
        <Clock :size="18" /><strong>{{ lib.history.length }}</strong><span>Historial</span>
      </RouterLink>
    </div>

    <template v-if="!installer.installed">
      <p class="group-h">Aplicación</p>
      <ul class="settings">
        <li class="item" role="button" tabindex="0" @click="installer.install()" @keydown.enter="installer.install()">
          <span class="ic"><Download :size="18" /></span>
          <span class="label">Instalar CEPREMIX <small>Ábrela como una app en este dispositivo</small></span>
          <ChevronRight :size="16" class="chev" />
        </li>
      </ul>
    </template>

    <p class="group-h">Apariencia y sonido</p>
    <ul class="settings">
      <li class="item" role="button" tabindex="0" @click="toggleTheme()" @keydown.enter="toggleTheme()">
        <span class="ic"><component :is="theme === 'dark' ? Moon : Sun" :size="18" /></span>
        <span class="label">Tema</span>
        <span class="val">{{ theme === 'dark' ? 'Oscuro' : 'Claro' }}</span>
        <ChevronRight :size="16" class="chev" />
      </li>
      <li class="item static">
        <span class="ic"><Smartphone :size="18" /></span>
        <span class="label">
          Sonido en segundo plano
          <small>{{
            player.engineName === 'audio'
              ? 'Audio directo: sigue sonando si cambias de app'
              : 'Reproductor de YouTube: se pausa al salir de la app'
          }}</small>
        </span>
        <span class="val" :class="player.engineName === 'audio' ? 'ok' : 'warn'">
          {{ player.engineName === 'audio' ? 'Sí' : 'No' }}
        </span>
      </li>
      <li class="item" role="button" tabindex="0" @click="toggleSpectrum()" @keydown.enter="toggleSpectrum()">
        <span class="ic"><BarChart3 :size="18" /></span>
        <span class="label">
          Espectro real
          <small>Las barras siguen la música. En iPhone puede cortar el audio con la pantalla bloqueada</small>
        </span>
        <span class="switch" :class="{ on: realSpectrum }" aria-hidden="true"><i /></span>
      </li>
      <li class="item" role="switch" tabindex="0" :aria-checked="canvasOn" @click="canvasOn = !canvasOn" @keydown.enter="canvasOn = !canvasOn">
        <span class="ic"><Clapperboard :size="18" /></span>
        <span class="label">
          Video de fondo
          <small v-if="canvasHeld">Apagado porque tu celular pide ahorrar datos o menos animaciones. Tócalo para verlo igual</small>
          <small v-else>Escenas del videoclip en el reproductor, si la canción lo tiene</small>
        </span>
        <span class="switch" :class="{ on: canvasOn }" aria-hidden="true"><i /></span>
      </li>
    </ul>

    <p class="group-h">Sin conexión</p>
    <ul class="settings">
      <li class="item" role="switch" tabindex="0" :aria-checked="offline.autoSave" @click="offline.setAutoSave(!offline.autoSave)" @keydown.enter="offline.setAutoSave(!offline.autoSave)">
        <span class="ic"><ArrowDownCircle :size="18" /></span>
        <span class="label">
          Guardar lo que escucho
          <small>Para volver a oírlo sin internet en este dispositivo</small>
        </span>
        <span class="switch" :class="{ on: offline.autoSave }" aria-hidden="true"><i /></span>
      </li>
      <li class="item" role="button" tabindex="0" @click="clearDownloads" @keydown.enter="clearDownloads">
        <span class="ic"><Trash2 :size="18" /></span>
        <span class="label">Eliminar descargas <small>{{ offline.downloads.length }} canciones · {{ usedMb }} MB</small></span>
        <ChevronRight :size="16" class="chev" />
      </li>
    </ul>

    <p class="ver">CEPREMIX · v0.2.0</p>
  </div>
</template>

<style scoped>
.profile {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}
.account { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.profile-editor { display: grid; gap: 12px; max-width: 560px; margin: 24px 0; padding: 20px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface); }
.editor-label { color: var(--text-muted); font-size: 13px; font-weight: 700; }
.avatar-options { display: flex; flex-wrap: wrap; gap: 8px; }
.avatar-option { display: grid; justify-items: center; gap: 6px; min-width: 84px; padding: 10px 6px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--bg-elev); color: var(--text-muted); font-size: 11px; }
.avatar-option.selected { border-color: var(--accent); color: var(--text); background: color-mix(in srgb, var(--accent) 10%, var(--bg-elev)); }
.avatar-option:active { transform: scale(.97); }
.avatar {
  flex-shrink: 0;
  display: grid;
  place-items: center;
  width: 84px;
  height: 84px;
  border-radius: 50%;
  color: #fff;
  font-size: 28px;
  font-weight: 800;
  box-shadow: var(--shadow-2);
}
.kicker {
  margin: 0 0 2px;
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.1em;
  color: var(--text-muted);
}
.account {
  margin-top: var(--space-5);
}
.sync svg { flex: none; }
.sync {
  display: flex;
  align-items: center;
  gap: 6px;
}
.stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: var(--space-2);
  margin-top: var(--space-6);
}
.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--space-4);
  border-radius: var(--radius);
  background: var(--card);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-card);
  color: var(--text-muted);
  text-decoration: none;
  font-size: 12px;
  transition: background 0.15s;
}
.stat:hover {
  background: var(--card-hover);
  box-shadow: var(--shadow-hover);
}
.stat strong {
  margin-top: 6px;
  font-size: 22px;
  color: var(--text);
}
.group-h {
  margin: var(--space-8) 0 var(--space-2);
  padding-left: var(--space-1);
  font-size: 13px;
  font-weight: 700;
  color: var(--text-muted);
}
/* Lista agrupada estilo iOS / Apple Music */
.settings {
  list-style: none;
  margin: 0;
  padding: 0;
  background: var(--card);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-card);
  border-radius: var(--radius-lg);
  overflow: hidden;
}
.item {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-height: 58px;
  padding: var(--space-3) var(--space-4);
  color: var(--text);
  cursor: pointer;
}
.item + .item {
  border-top: 1px solid var(--border);
}
.item:hover {
  background: var(--surface-2);
}
.ic {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-sm);
  background: linear-gradient(140deg, color-mix(in srgb, var(--accent) 34%, transparent), color-mix(in srgb, var(--accent) 12%, transparent));
  color: var(--accent);
  flex-shrink: 0;
}
.label {
  flex: 1;
  display: flex;
  flex-direction: column;
  font-size: 15px;
}
.label small {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
}
.val {
  color: var(--text-muted);
  font-size: 14px;
}
.val.ok {
  color: var(--accent);
  font-weight: 700;
}
.val.warn {
  color: var(--gold);
  font-weight: 700;
}
.item.static {
  cursor: default;
}
.item.static:hover {
  background: none;
}
.chev {
  color: var(--text-subtle);
}
.switch {
  flex-shrink: 0;
  position: relative;
  width: 46px;
  height: 28px;
  border-radius: 999px;
  background: var(--surface-3);
  transition: background 0.2s;
}
.switch i {
  position: absolute;
  top: 3px;
  left: 3px;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.3);
  transition: transform 0.25s var(--ease-spring);
}
.switch.on {
  background: var(--grad-accent);
}
.switch.on i {
  transform: translateX(18px);
}
.ver {
  margin-top: var(--space-8);
  text-align: center;
  color: var(--text-subtle);
  font-size: 12px;
}
@media (min-width: 1024px) {
  .page {
    --gutter: var(--space-8);
    max-width: 760px;
    margin-inline: auto;
  }
  .avatar {
    width: 128px;
    height: 128px;
    font-size: 40px;
  }
}
</style>
