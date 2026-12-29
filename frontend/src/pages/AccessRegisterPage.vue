<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { MailCheck, ShieldAlert } from 'lucide-vue-next'
import EmptyState from '@/shared/ui/EmptyState.vue'
import { ApiError } from '@/shared/lib/api'
import { useUiStore } from '@/shared/lib/ui.store'
import { useAuthStore } from '@/features/auth/auth.store'
import { clearPending, loadPending } from '@/features/auth/pending-registration'

/*
 * Se llega aquí DESPUÉS de que Cloudflare Access confirme el correo con su código (la ruta
 * está bajo /acceso/*). El servidor compara ese correo con el del formulario y crea la cuenta.
 */
const router = useRouter()
const auth = useAuthStore()
const ui = useUiStore()
const problem = ref('')
const otherEmail = ref(false)
const retry = ref(false)

async function finish(): Promise<void> {
  problem.value = ''
  otherEmail.value = retry.value = false
  const pending = loadPending()
  if (!pending) {
    void router.replace({ name: 'login', query: { mode: 'register' } })
    return
  }
  try {
    await auth.confirmWithAccess(pending.pending)
    clearPending()
    ui.toast(`Hola, ${auth.displayName}`)
    void router.replace('/')
  } catch (e) {
    problem.value = e instanceof ApiError && e.status ? e.message : 'No hay conexión con el servidor'
    otherEmail.value = e instanceof ApiError && (e.body as { reason?: string } | null)?.reason === 'other_email'
    retry.value = !(e instanceof ApiError) || !e.status || e.status >= 500
  }
}
function back(): void {
  clearPending()
  void router.replace({ name: 'login', query: { mode: 'register' } })
}
onMounted(finish)
</script>

<template>
  <div class="page state">
    <EmptyState v-if="!problem" :icon="MailCheck" title="Creando tu cuenta…" hint="Tu correo ya está confirmado" />
    <template v-else>
      <EmptyState
        :icon="ShieldAlert"
        title="No se pudo crear la cuenta"
        :hint="otherEmail ? `${problem}. Cierra la sesión de Cloudflare y vuelve a registrarte.` : problem"
      />
      <div class="actions">
        <button v-if="retry" class="btn btn--accent" @click="finish">Reintentar</button>
        <a v-if="otherEmail" class="btn btn--accent" href="/cdn-cgi/access/logout" target="_blank" rel="noopener">Cerrar sesión de Cloudflare</a>
        <button class="btn" @click="back">Volver al registro</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.state {
  display: grid;
  align-content: center;
  max-width: 520px;
  min-height: 100dvh;
  margin: 0 auto;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
}
.actions a {
  text-decoration: none;
}
</style>
