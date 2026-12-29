<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useNow } from '@vueuse/core'
import { ArrowLeft, MailCheck } from 'lucide-vue-next'

const props = defineProps<{ email: string; resendAt: number; busy: boolean; error: string }>()
const emit = defineEmits<{ verify: [code: string]; resend: []; back: [] }>()

const code = ref('')
const input = ref<HTMLInputElement | null>(null)
const now = useNow({ interval: 1000 })
const wait = computed(() => Math.max(0, Math.ceil((props.resendAt - now.value.getTime()) / 1000)))

/** Admite pegar "123 456"; con la sexta cifra se envía solo. */
function onInput(event: Event): void {
  const el = event.target as HTMLInputElement
  const next = el.value.replace(/\D/g, '').slice(0, 6)
  const changed = next !== code.value
  code.value = next
  el.value = next
  if (changed && next.length === 6 && !props.busy) emit('verify', next)
}
function submit(): void {
  if (code.value.length === 6 && !props.busy) emit('verify', code.value)
}
watch(
  () => props.error,
  (error) => {
    if (error) input.value?.select()
  },
)
watch(
  () => props.resendAt,
  () => {
    code.value = ''
    input.value?.focus()
  },
)
onMounted(() => input.value?.focus())
</script>

<template>
  <form class="verify" @submit.prevent="submit">
    <span class="mark"><MailCheck :size="26" /></span>
    <h1 class="large-title">Revisa tu correo</h1>
    <p class="lead">Enviamos un código de 6 cifras a <strong>{{ email }}</strong></p>

    <input
      ref="input"
      class="code"
      :class="{ wrong: error }"
      :value="code"
      type="text"
      inputmode="numeric"
      autocomplete="one-time-code"
      placeholder="000000"
      aria-label="Código de 6 cifras"
      :aria-invalid="!!error"
      @input="onInput"
    />
    <p v-if="error" class="problem" role="alert">{{ error }}</p>

    <button class="btn btn--accent confirm" type="submit" :disabled="code.length !== 6 || busy">
      {{ busy ? 'Un momento…' : 'Confirmar y entrar' }}
    </button>
    <button class="link" type="button" :disabled="wait > 0 || busy" @click="emit('resend')">
      {{ wait > 0 ? `Reenviar código en ${wait} s` : 'Reenviar código' }}
    </button>
    <p class="tip">¿No lo ves? Puede tardar un minuto. Mira también en Spam o Promociones.</p>
    <button class="link back" type="button" :disabled="busy" @click="emit('back')">
      <ArrowLeft :size="15" /> Cambiar el correo
    </button>
  </form>
</template>

<style scoped>
.verify {
  display: grid;
  justify-items: center;
  text-align: center;
}
.mark {
  display: grid;
  place-items: center;
  width: 60px;
  height: 60px;
  margin-bottom: 16px;
  border-radius: 20px;
  background: color-mix(in srgb, var(--accent) 14%, transparent);
  color: var(--accent);
}
.verify h1 {
  font-size: clamp(26px, 4vw, 32px);
  letter-spacing: -.04em;
}
.lead {
  margin: 8px 0 22px;
  color: var(--text-muted);
  line-height: 1.5;
}
.lead strong {
  color: var(--text);
  overflow-wrap: anywhere;
}
.code {
  width: 100%;
  height: 68px;
  padding: 0 0 0 .32em;
  border: 1px solid var(--border-strong);
  border-radius: 18px;
  outline: none;
  background: var(--surface);
  color: var(--text);
  font-size: 32px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  letter-spacing: .32em;
  text-align: center;
}
.code::placeholder {
  color: var(--text-subtle);
  opacity: .35;
}
.code:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 14%, transparent);
}
.code.wrong {
  border-color: var(--danger);
}
.problem {
  margin: 10px 0 0;
  color: var(--danger);
  font-size: 14px;
}
.confirm {
  width: 100%;
  height: 52px;
  margin: 16px 0 6px;
  border-radius: 15px;
  font-size: 15px;
}
.confirm:disabled {
  opacity: .55;
}
.link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  padding: 0 12px;
  border: 0;
  background: none;
  color: var(--accent);
  font-size: 14px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.link:disabled {
  color: var(--text-subtle);
}
.tip {
  max-width: 34ch;
  margin: 0 0 4px;
  color: var(--text-subtle);
  font-size: 12px;
  line-height: 1.5;
}
.back {
  color: var(--text-muted);
}
</style>
