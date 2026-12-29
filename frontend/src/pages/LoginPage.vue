<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { User, Lock, KeyRound, BadgeCheck, Eye, EyeOff, Check } from 'lucide-vue-next'
import { useAuthStore } from '@/features/auth/auth.store'
import { useUiStore } from '@/shared/lib/ui.store'
import { apiFetch } from '@/shared/lib/api'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ui = useUiStore()

const mode = ref<'login' | 'register'>(route.query.mode === 'register' ? 'register' : 'login')
const username = ref('')
const displayName = ref('')
const password = ref('')
const confirmPassword = ref('')
const code = ref('')
const error = ref('')
const busy = ref(false)
const codeRequired = ref(false)
const showPassword = ref(false)
const showConfirmPassword = ref(false)

onMounted(async () => {
  try {
    const cfg = await apiFetch<{ registration_code_required: boolean }>('/api/auth/config')
    codeRequired.value = cfg.registration_code_required
  } catch {
    /* sin backend: el error saldrá al enviar */
  }
})

const passwordValid = computed(() => password.value.length >= 6)
const passwordsMatch = computed(
  () => confirmPassword.value.length > 0 && password.value === confirmPassword.value,
)
const canSubmit = computed(() => {
  const credentialsValid =
    username.value.trim().length >= 3 &&
    password.value.length >= (mode.value === 'register' ? 6 : 1)
  const registrationValid =
    mode.value !== 'register' ||
    (passwordValid.value &&
      passwordsMatch.value &&
      (!codeRequired.value || code.value.trim().length > 0))
  return credentialsValid && registrationValid
})

function switchMode(m: 'login' | 'register'): void {
  mode.value = m
  confirmPassword.value = ''
  showPassword.value = false
  showConfirmPassword.value = false
  error.value = ''
}

async function submit(): Promise<void> {
  if (!canSubmit.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (mode.value === 'login') {
      await auth.login(username.value.trim(), password.value)
    } else {
      await auth.register({
        username: username.value.trim(),
        password: password.value,
        display_name: displayName.value.trim(),
        code: code.value.trim(),
      })
    }
    ui.toast(`Hola, ${auth.displayName}`)
    const next = typeof route.query.next === 'string' ? route.query.next : '/'
    void router.replace(next.startsWith('/') && !next.startsWith('//') ? next : '/')
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'No se pudo completar'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="page login">
    <div class="card">
      <div class="brand">
        <span class="brand-mark"><img src="/favicon.svg" alt="" class="logo" /></span>
        <span class="brand-copy">
          <strong>CEPREMIX</strong>
          <small>ESCUCHA · DESCUBRE · COMPARTE</small>
        </span>
      </div>
      <h1 class="large-title">{{ mode === 'login' ? 'Inicia sesión' : 'Crea tu cuenta' }}</h1>
      <p class="subtitle">
        {{
          mode === 'login'
            ? 'Tus playlists y favoritos, en cualquier dispositivo.'
            : 'Crea tu perfil y guarda tus playlists, favoritos e historial.'
        }}
      </p>

      <div class="switch" role="tablist" aria-label="Acceso a la cuenta">
        <button class="chip" :class="{ on: mode === 'login' }" role="tab" :aria-selected="mode === 'login'" @click="switchMode('login')">
          Entrar
        </button>
        <button class="chip" :class="{ on: mode === 'register' }" role="tab" :aria-selected="mode === 'register'" @click="switchMode('register')">
          Crear cuenta
        </button>
      </div>

      <form class="form" @submit.prevent="submit">
        <label class="field">
          <User :size="16" />
          <input
            v-model="username"
            placeholder="Usuario"
            aria-label="Usuario"
            autocomplete="username"
            autocapitalize="none"
            spellcheck="false"
          />
        </label>
        <label v-if="mode === 'register'" class="field">
          <BadgeCheck :size="16" />
          <input v-model="displayName" placeholder="Nombre visible (ej. Ana Pérez)" aria-label="Nombre visible" autocomplete="name" />
        </label>
        <div class="field password-field">
          <Lock :size="16" />
          <input
            v-model="password"
            id="account-password"
            :type="showPassword ? 'text' : 'password'"
            :placeholder="mode === 'register' ? 'Contraseña (mín. 6)' : 'Contraseña'"
            aria-label="Contraseña"
            :aria-describedby="mode === 'register' ? 'password-guidance' : undefined"
            :autocomplete="mode === 'register' ? 'new-password' : 'current-password'"
          />
          <button
            class="password-toggle"
            type="button"
            :aria-label="showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'"
            :aria-pressed="showPassword"
            @click="showPassword = !showPassword"
          >
            <EyeOff v-if="showPassword" :size="18" />
            <Eye v-else :size="18" />
          </button>
        </div>
        <div v-if="mode === 'register'" id="password-guidance" class="password-guidance" aria-live="polite">
          <span class="password-rule" :class="{ complete: passwordValid }">
            <span class="rule-icon"><Check v-if="passwordValid" :size="12" /></span>
            Usa al menos 6 caracteres
          </span>
        </div>
        <div v-if="mode === 'register'" class="field password-field" :class="{ 'field--invalid': confirmPassword.length > 0 && !passwordsMatch, 'field--valid': passwordsMatch }">
          <Lock :size="16" />
          <input
            v-model="confirmPassword"
            :type="showConfirmPassword ? 'text' : 'password'"
            placeholder="Confirmar contraseña"
            aria-label="Confirmar contraseña"
            aria-describedby="confirm-password-status"
            :aria-invalid="confirmPassword.length > 0 && !passwordsMatch"
            autocomplete="new-password"
          />
          <button
            class="password-toggle"
            type="button"
            :aria-label="showConfirmPassword ? 'Ocultar confirmación' : 'Mostrar confirmación'"
            :aria-pressed="showConfirmPassword"
            @click="showConfirmPassword = !showConfirmPassword"
          >
            <EyeOff v-if="showConfirmPassword" :size="18" />
            <Eye v-else :size="18" />
          </button>
        </div>
        <p v-if="mode === 'register'" id="confirm-password-status" class="match-status" :class="{ complete: passwordsMatch, mismatch: confirmPassword.length > 0 && !passwordsMatch }" aria-live="polite">
          <span class="status-icon"><Check v-if="passwordsMatch" :size="12" /></span>
          <span v-if="passwordsMatch">Las contraseñas coinciden</span>
          <span v-else-if="confirmPassword.length > 0">Las contraseñas no coinciden</span>
          <span v-else>Vuelve a escribir tu contraseña para confirmarla</span>
        </p>
        <label v-if="mode === 'register' && codeRequired" class="field">
          <KeyRound :size="16" />
          <input v-model="code" placeholder="Código de la oficina" aria-label="Código de registro" />
        </label>

        <p v-if="error" class="error" role="alert">{{ error }}</p>

        <button class="btn btn--accent submit" type="submit" :disabled="!canSubmit || busy">
          {{ busy ? 'Un momento…' : mode === 'login' ? 'Entrar' : 'Crear cuenta' }}
        </button>
      </form>

      <div class="future-auth">
        <div class="divider"><span>O CONTINÚA CON</span></div>
        <button type="button" class="provider-button google-button" @click="ui.toast('El acceso con Google estará disponible próximamente')">
          <svg class="google-mark" viewBox="0 0 48 48" aria-hidden="true">
            <path fill="#4285F4" d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11c-.5 2.5-2 4.7-4.2 6.1l6.8 5.3c4-3.7 6-9.2 6-15.1z" />
            <path fill="#34A853" d="M24 44c5.5 0 10.1-1.8 13.4-4.9l-6.8-5.3c-1.8 1.2-4 1.9-6.6 1.9-5.1 0-9.4-3.4-11-8.1L6 33c3.3 6.5 10 11 18 11z" />
            <path fill="#FBBC05" d="M13 27.6c-.4-1.1-.7-2.3-.7-3.6s.2-2.5.7-3.6L6 15c-1.4 2.7-2.2 5.7-2.2 9s.8 6.3 2.2 9l7-5.4z" />
            <path fill="#EA4335" d="M24 12c3 0 5.7 1 7.8 3.1l5.8-5.8C34.1 6 29.5 4 24 4 14 4 5.8 9.5 2.2 17l7 5.4c1.6-4.7 5.9-8.1 11-8.1z" />
          </svg>
          <span class="google-button-label">Continuar con Google</span>
        </button>
        <p class="future-note">Google estará disponible próximamente. Por ahora, usa tu cuenta CEPREMIX.</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  max-width: none;
  min-height: 100dvh;
  padding: 24px var(--space-4);
  isolation: isolate;
}
.login::before {
  position: absolute;
  z-index: -1;
  inset: 0;
  content: '';
  pointer-events: none;
  background:
    radial-gradient(ellipse at 50% 20%, color-mix(in srgb, var(--accent) 8%, transparent), transparent 48%),
    radial-gradient(ellipse at 50% 80%, color-mix(in srgb, var(--ambient) 9%, transparent), transparent 58%);
}
.card {
  width: min(100%, 460px);
  margin: clamp(20px, 5vh, 56px) auto 0;
  padding: clamp(24px, 4vw, 36px);
  border: 1px solid var(--border-strong);
  border-radius: 28px;
  background: linear-gradient(155deg, color-mix(in srgb, var(--bg-elev) 92%, var(--accent) 8%), var(--bg-elev) 54%);
  box-shadow: var(--shadow-2), 0 0 72px color-mix(in srgb, var(--accent) 5%, transparent);
  backdrop-filter: blur(18px);
}
.login .card {
  margin: 0 auto;
}
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 26px;
}
.brand-mark {
  display: grid;
  place-items: center;
  width: 50px;
  height: 50px;
  border: 1px solid color-mix(in srgb, var(--accent) 38%, transparent);
  border-radius: 16px;
  background: linear-gradient(145deg, color-mix(in srgb, var(--accent) 18%, var(--surface)), var(--surface));
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, .08), 0 8px 24px color-mix(in srgb, var(--accent) 12%, transparent);
}
.logo {
  width: 30px;
  height: 30px;
}
.brand-copy {
  display: grid;
  gap: 3px;
}
.brand-copy strong {
  color: var(--text);
  font-size: 15px;
  font-weight: 850;
  letter-spacing: .035em;
}
.brand-copy small {
  color: var(--text-muted);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: .13em;
}
.card h1 {
  font-size: clamp(30px, 4vw, 36px);
  letter-spacing: -.045em;
}
.card > .subtitle {
  max-width: 36ch;
  margin-top: 8px;
  line-height: 1.55;
}
.switch {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  margin: 26px 0 20px;
  padding: 4px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: color-mix(in srgb, var(--surface) 82%, transparent);
}
.switch .chip {
  justify-content: center;
  height: 40px;
  border-color: transparent;
  background: transparent;
  color: var(--text-muted);
}
.switch .chip:hover {
  background: color-mix(in srgb, var(--text) 6%, transparent);
}
.switch .chip.on {
  border-color: transparent;
  background: var(--surface-3);
  color: var(--text);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, .06), 0 2px 6px rgba(0, 0, 0, .16);
}
.form {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.form .field {
  height: 52px;
  border-color: var(--border);
  border-radius: 14px;
  background: color-mix(in srgb, var(--surface) 88%, transparent);
}
.form .field:focus-within {
  border-color: color-mix(in srgb, var(--accent) 55%, var(--border));
  background: var(--surface);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 10%, transparent);
}
.form .field > svg {
  flex: none;
  color: var(--text-subtle);
}
.form .field:focus-within > svg {
  color: var(--accent);
}
.password-field input {
  padding: 0;
}
.password-field.field--invalid {
  border-color: color-mix(in srgb, var(--danger) 58%, var(--border));
}
.password-field.field--valid {
  border-color: color-mix(in srgb, var(--accent) 50%, var(--border));
}
.password-toggle {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  padding: 0;
  border: 0;
  border-radius: 10px;
  background: transparent;
  color: var(--text-subtle);
  transition: background .15s ease, color .15s ease, transform .15s ease;
}
.password-toggle:hover {
  background: color-mix(in srgb, var(--text) 8%, transparent);
  color: var(--text);
}
.password-toggle:active {
  transform: scale(.9);
}
.password-guidance {
  margin: -5px 2px -2px;
}
.password-rule,
.match-status {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--text-subtle);
  font-size: 11px;
  line-height: 1.4;
  transition: color .16s ease;
}
.rule-icon,
.status-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 16px;
  height: 16px;
  border: 1px solid var(--border-strong);
  border-radius: 50%;
  color: var(--accent-ink);
}
.password-rule.complete,
.match-status.complete {
  color: var(--accent);
}
.password-rule.complete .rule-icon,
.match-status.complete .status-icon {
  border-color: var(--accent);
  background: var(--accent);
}
.match-status {
  min-height: 16px;
  margin: -5px 2px -2px;
}
.match-status.mismatch {
  color: var(--danger);
}
.match-status.mismatch .status-icon {
  border-color: var(--danger);
  background: color-mix(in srgb, var(--danger) 14%, transparent);
}
.error {
  margin: 0;
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--danger) 14%, transparent);
  color: var(--danger);
  font-size: 14px;
}
.submit {
  height: 52px;
  margin-top: var(--space-2);
  border-radius: 15px;
  font-size: 15px;
  box-shadow: 0 8px 22px color-mix(in srgb, var(--accent) 18%, transparent);
  transition: transform .16s ease, box-shadow .16s ease, background .16s ease;
}
.submit:not(:disabled):hover {
  transform: translateY(-1px);
  box-shadow: 0 12px 28px color-mix(in srgb, var(--accent) 25%, transparent);
}
.submit:disabled {
  opacity: 0.55;
  pointer-events: none;
}
.future-auth {
  display: grid;
  gap: 10px;
  margin-top: 24px;
}
.divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 0 0 2px;
  color: var(--text-subtle);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: .12em;
}
.divider::before,
.divider::after {
  height: 1px;
  flex: 1;
  content: '';
  background: var(--border);
}
.provider-button {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 58px;
  padding: 9px 12px;
  border: 1px solid var(--border-strong);
  border-radius: 15px;
  color: var(--text);
  text-align: left;
  transition: transform .16s ease, border-color .16s ease, box-shadow .16s ease;
}
.provider-button:hover {
  transform: translateY(-1px);
  border-color: color-mix(in srgb, var(--accent) 35%, var(--border-strong));
  box-shadow: 0 8px 20px rgba(0, 0, 0, .16);
}
.provider-button:active {
  transform: scale(.99);
}
.google-button {
  justify-content: center;
  min-height: 54px;
  gap: 12px;
  border-color: #dadce0;
  background: #fff;
  color: #3c4043;
  box-shadow: 0 1px 2px rgba(60, 64, 67, .18), 0 1px 3px rgba(60, 64, 67, .1);
}
.google-button:hover {
  border-color: #c8d7f0;
  background: #f8faff;
  box-shadow: 0 3px 8px rgba(60, 64, 67, .2);
}
.google-mark {
  flex: none;
  width: 22px;
  height: 22px;
}
.google-button-label {
  font-size: 14px;
  font-weight: 600;
}
.future-note {
  margin: 2px 0 0;
  color: var(--text-subtle);
  font-size: 11px;
  line-height: 1.45;
  text-align: center;
}
@media (min-width: 1024px) {
  .login {
    padding: 32px;
  }
}
@media (min-width: 1024px) and (max-height: 850px) {
  .card {
    padding: 18px 30px;
  }
  .brand {
    margin-bottom: 12px;
  }
  .brand-mark {
    width: 44px;
    height: 44px;
  }
  .switch {
    margin: 14px 0 12px;
  }
  .switch .chip {
    height: 36px;
  }
  .form {
    gap: 9px;
  }
  .form .field {
    height: 44px;
  }
  .submit {
    height: 44px;
    margin-top: 0;
  }
  .future-auth {
    gap: 6px;
    margin-top: 12px;
  }
  .provider-button {
    min-height: 46px;
    padding: 7px 10px;
  }
}
@media (max-width: 640px) {
  .card {
    padding: 20px;
    border-radius: 24px;
  }
  .brand {
    margin-bottom: 18px;
  }
  .brand-mark {
    width: 44px;
    height: 44px;
    border-radius: 14px;
  }
  .switch {
    margin: 18px 0 14px;
  }
  .switch .chip {
    height: 38px;
  }
  .form {
    gap: 10px;
  }
  .form .field {
    height: 48px;
  }
  .submit {
    height: 48px;
    margin-top: 0;
  }
  .future-auth {
    gap: 8px;
    margin-top: 18px;
  }
  .provider-button {
    min-height: 52px;
    padding: 8px 10px;
  }
}
</style>
