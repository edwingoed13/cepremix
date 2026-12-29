<script setup lang="ts">
import { ref, computed, nextTick, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { User, Lock, KeyRound, BadgeCheck, Eye, EyeOff, Check, Mail, ShieldCheck } from 'lucide-vue-next'
import { useAuthStore } from '@/features/auth/auth.store'
import { useUiStore } from '@/shared/lib/ui.store'
import { apiFetch, ApiError } from '@/shared/lib/api'
import GoogleButton from '@/features/auth/GoogleButton.vue'
import VerifyEmailStep from '@/features/auth/VerifyEmailStep.vue'
import { isEmail, isUsername, passwordRules, suggestEmail } from '@/features/auth/register-rules'
import { ACCESS_REGISTER_PATH, clearPending, loadPending, savePending, type SavedPending } from '@/features/auth/pending-registration'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ui = useUiStore()

const mode = ref<'login' | 'register'>(route.query.mode === 'register' ? 'register' : 'login')
const username = ref('')
const email = ref('')
/** Campos por los que ya se pasó: hasta entonces no se marcan como erróneos. */
const touched = ref({ username: false, email: false })
const serverError = ref<{ field: string; value: string; message: string } | null>(null)
const waiting = ref<SavedPending | null>(null)
const saved = loadPending()
if (saved && saved.method !== 'cloudflare') waiting.value = saved // el de Cloudflare sigue en su página
const emailLogin = ref(false)
const viaCloudflare = ref(false)
const displayName = ref('')
const password = ref('')
const confirmPassword = ref('')
const code = ref('')
const error = ref('')
const busy = ref(false)
const codeRequired = ref(false)
const googleClientId = ref<string | null>(null)
const showPassword = ref(false)
const showConfirmPassword = ref(false)

onMounted(async () => {
  try {
    const cfg = await apiFetch<{ registration_code_required: boolean; google_client_id?: string | null; email_verification?: boolean; verification_method?: string | null }>('/api/auth/config')
    codeRequired.value = cfg.registration_code_required
    googleClientId.value = cfg.google_client_id ?? null
    emailLogin.value = !!cfg.email_verification
    viaCloudflare.value = cfg.verification_method === 'cloudflare'
  } catch {
    /* sin backend: el error saldrá al enviar */
  }
})

const rules = computed(() => passwordRules(password.value, username.value, email.value))
const passwordValid = computed(() => rules.value.every((rule) => rule.ok))
const emailSuggestion = computed(() => suggestEmail(email.value))
/** Un rechazo del servidor se muestra junto a su campo hasta que se cambia el valor. */
function rejected(field: string, value: string): string {
  const e = serverError.value
  return e?.field === field && e.value === value ? e.message : ''
}
const usernameError = computed(
  () =>
    rejected('username', username.value) ||
    (touched.value.username && username.value && !isUsername(username.value)
      ? 'De 3 a 24 caracteres: letras sin tilde, números, punto o guion'
      : ''),
)
const emailError = computed(
  () =>
    rejected('email', email.value) ||
    (touched.value.email && email.value && !isEmail(email.value) ? 'Escribe un correo válido, por ejemplo ana@gmail.com' : ''),
)
const passwordsMatch = computed(
  () => confirmPassword.value.length > 0 && password.value === confirmPassword.value,
)
const canSubmit = computed(() =>
  mode.value === 'login'
    ? username.value.trim().length >= 3 && password.value.length > 0
    : isUsername(username.value) &&
      isEmail(email.value) &&
      passwordValid.value &&
      passwordsMatch.value &&
      (!codeRequired.value || code.value.trim().length > 0),
)

/** Lo primero que falta para crear la cuenta, y el campo donde se corrige. */
const missing = computed<{ message: string; field: string } | null>(() => {
  if (!isUsername(username.value))
    return { message: username.value ? 'Revisa el usuario' : 'Escribe un usuario', field: 'account-username' }
  if (!isEmail(email.value)) return { message: email.value ? 'Revisa el correo' : 'Escribe tu correo', field: 'account-email' }
  const rule = rules.value.find((r) => !r.ok)
  if (rule) return { message: rule.fix, field: 'account-password' }
  if (!passwordsMatch.value) return { message: 'Repite la misma contraseña para confirmarla', field: 'account-confirm' }
  if (codeRequired.value && !code.value.trim()) return { message: 'Escribe el código de la oficina', field: 'account-code' }
  return null
})
/** Tras pulsar «Crear cuenta» con algo pendiente, lo que falta se marca en rojo. */
const attempted = ref(false)

function switchMode(m: 'login' | 'register'): void {
  mode.value = m
  confirmPassword.value = ''
  attempted.value = false
  showPassword.value = false
  showConfirmPassword.value = false
  error.value = ''
}

/** `access` devuelve false si aún falta un paso para tener sesión. */
async function enter(access: () => Promise<void | false>): Promise<void> {
  if (busy.value) return
  busy.value = true
  error.value = ''
  serverError.value = null
  try {
    if ((await access()) === false) return
    clearPending()
    ui.toast(`Hola, ${auth.displayName}`)
    const next = typeof route.query.next === 'string' ? route.query.next : '/'
    void router.replace(next.startsWith('/') && !next.startsWith('//') ? next : '/')
  } catch (e) {
    const field = e instanceof ApiError ? (e.body as { field?: string } | null)?.field : undefined
    if (field === 'username' || field === 'email') {
      const value = field === 'email' ? email.value : username.value
      serverError.value = { field, value, message: (e as ApiError).message }
      await nextTick()
      document.getElementById(`account-${field}`)?.focus()
    } else {
      error.value = e instanceof TypeError ? 'No hay conexión con el servidor. Inténtalo de nuevo' : e instanceof Error ? e.message : 'No se pudo completar'
    }
  } finally {
    busy.value = false
  }
}

async function register(): Promise<void | false> {
  const pending = await auth.register({
    username: username.value.trim(),
    email: email.value.trim(),
    password: password.value,
    display_name: displayName.value.trim(),
    code: code.value.trim(),
  })
  if (!pending) return
  const next = savePending(pending)
  if (next.method === 'cloudflare') window.location.assign(ACCESS_REGISTER_PATH)
  else waiting.value = next
  return false
}
function submit(): void {
  if (mode.value === 'register' && missing.value) {
    attempted.value = true
    touched.value = { username: true, email: true }
    document.getElementById(missing.value.field)?.focus()
    return
  }
  if (!canSubmit.value) return
  void enter(mode.value === 'login' ? () => auth.login(username.value.trim(), password.value) : register)
}
function verify(mailCode: string): void {
  const pending = waiting.value?.pending
  if (pending) void enter(() => auth.verifyRegistration(pending, mailCode))
}
async function resend(): Promise<void> {
  if (!waiting.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    waiting.value = savePending(await auth.resendCode(waiting.value.pending))
    ui.toast('Te enviamos un código nuevo')
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : 'No hay conexión con el servidor. Inténtalo de nuevo'
  } finally {
    busy.value = false
  }
}
/** Volver al formulario (lo escrito sigue ahí) para corregir el correo. */
function editRegistration(): void {
  clearPending()
  waiting.value = null
  switchMode('register')
}
function submitGoogle(credential: string): void {
  void enter(() => auth.loginWithGoogle(credential, code.value.trim()))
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
      <VerifyEmailStep
        v-if="waiting"
        :email="waiting.email"
        :resend-at="waiting.resendAt"
        :busy="busy"
        :error="error"
        @verify="verify"
        @resend="resend"
        @back="editRegistration"
      />
      <template v-else>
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

      <form class="form" novalidate @submit.prevent="submit">
        <label class="field" :class="{ 'field--invalid': mode === 'register' && usernameError }">
          <User :size="16" />
          <input
            id="account-username"
            v-model="username"
            :placeholder="mode === 'login' && emailLogin ? 'Usuario o correo' : 'Usuario'"
            :aria-label="mode === 'login' && emailLogin ? 'Usuario o correo' : 'Usuario'"
            :aria-invalid="mode === 'register' && !!usernameError"
            aria-describedby="username-error"
            autocomplete="username"
            autocapitalize="none"
            spellcheck="false"
            @blur="touched.username = true"
          />
        </label>
        <p v-if="mode === 'register' && usernameError" id="username-error" class="hint" role="alert">{{ usernameError }}</p>
        <label v-if="mode === 'register'" class="field" :class="{ 'field--invalid': emailError, 'field--valid': isEmail(email) && !emailError }">
          <Mail :size="16" />
          <input
            id="account-email"
            v-model="email"
            type="email"
            inputmode="email"
            placeholder="Correo electrónico"
            aria-label="Correo electrónico"
            :aria-invalid="!!emailError"
            aria-describedby="email-error"
            autocomplete="email"
            autocapitalize="none"
            spellcheck="false"
            @blur="touched.email = true"
          />
        </label>
        <p v-if="mode === 'register' && emailError" id="email-error" class="hint" role="alert">{{ emailError }}</p>
        <button v-else-if="mode === 'register' && emailSuggestion" type="button" class="suggestion" @click="email = emailSuggestion">
          ¿Quisiste decir <strong>{{ emailSuggestion }}</strong>?
        </button>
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
            :placeholder="mode === 'register' ? 'Crea una contraseña' : 'Contraseña'"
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
          <span v-for="rule in rules" :key="rule.text" class="password-rule" :class="{ complete: rule.ok, missing: attempted && !rule.ok }">
            <span class="rule-icon"><Check v-if="rule.ok" :size="12" /></span>
            {{ rule.text }}
          </span>
        </div>
        <div v-if="mode === 'register'" class="field password-field" :class="{ 'field--invalid': confirmPassword.length > 0 && !passwordsMatch, 'field--valid': passwordsMatch }">
          <Lock :size="16" />
          <input
            id="account-confirm"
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
          <input id="account-code" v-model="code" placeholder="Código de la oficina" aria-label="Código de registro" />
        </label>

        <p v-if="mode === 'register' && viaCloudflare" class="next-step">
          <ShieldCheck :size="16" /> Al continuar, Cloudflare te pedirá este mismo correo y te enviará un código para confirmarlo.
        </p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-else-if="mode === 'register' && attempted && missing" class="error" role="alert">{{ missing.message }}</p>

        <button class="btn btn--accent submit" type="submit" :disabled="busy || (mode === 'login' && !canSubmit)">
          {{ busy ? 'Un momento…' : mode === 'login' ? 'Entrar' : 'Crear cuenta' }}
        </button>
      </form>

      <div v-if="googleClientId" class="future-auth">
        <div class="divider"><span>O CONTINÚA CON</span></div>
        <GoogleButton :client-id="googleClientId" @credential="submitGoogle" />
      </div>
      </template>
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
.form .field.field--invalid {
  border-color: color-mix(in srgb, var(--danger) 58%, var(--border));
}
.form .field.field--valid {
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
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px 10px;
  margin: -3px 2px 0;
}
.hint,
.suggestion {
  margin: -5px 2px -2px;
  color: var(--danger);
  font-size: 12px;
  line-height: 1.4;
}
.suggestion {
  min-height: 32px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--text-muted);
  text-align: left;
  overflow-wrap: anywhere;
}
.suggestion strong {
  color: var(--accent);
  text-decoration: underline;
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
.password-rule.missing {
  color: var(--danger);
}
.password-rule.missing .rule-icon {
  border-color: var(--danger);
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
.next-step {
  display: flex;
  gap: 8px;
  margin: 2px 2px 0;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.5;
}
.next-step svg {
  flex: none;
  margin-top: 1px;
  color: var(--accent);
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
}
[data-theme='light'] .switch .chip.on {
  background: #fff;
  box-shadow: var(--shadow-1);
}
</style>
