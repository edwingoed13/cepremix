/** Reglas del formulario de registro. El servidor (accounts.py) aplica las mismas y decide. */
const EMAIL =
  /^[a-z0-9!#$%&'*+/=?^_`{|}~-]+(\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*@([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])$/

export function isEmail(value: string): boolean {
  const email = value.trim().toLowerCase()
  return email.length <= 254 && email.indexOf('@') <= 64 && EMAIL.test(email)
}

export function isUsername(value: string): boolean {
  return /^[A-Za-z0-9._-]{3,24}$/.test(value.trim())
}

export function passwordRules(password: string, username: string, email: string): { text: string; ok: boolean; fix: string }[] {
  const low = password.toLowerCase()
  const own = [username, email.split('@')[0] ?? ''].map((part) => part.trim().toLowerCase())
  const bytes = new TextEncoder().encode(password).length
  return [
    bytes > 72 ? { text: 'Máximo 72 caracteres', ok: false, fix: 'La contraseña es demasiado larga' } : { text: '8 caracteres o más', ok: [...password].length >= 8, fix: 'La contraseña necesita al menos 8 caracteres' },
    { text: 'Una letra', ok: /\p{L}/u.test(password), fix: 'A la contraseña le falta una letra' },
    { text: 'Un número', ok: /[0-9]/.test(password), fix: 'A la contraseña le falta un número' },
    {
      text: 'Sin tu usuario ni correo',
      ok: password.length > 0 && !own.some((part) => part.length >= 4 && low.includes(part)),
      fix: 'La contraseña no puede llevar tu usuario ni tu correo',
    },
  ]
}

const DOMAINS = ['gmail.com', 'hotmail.com', 'outlook.com', 'outlook.es', 'yahoo.com', 'yahoo.es', 'icloud.com', 'live.com']

/** Distancia de edición que cuenta como un solo error intercambiar dos letras seguidas. */
function distance(a: string, b: string): number {
  const d = Array.from({ length: a.length + 1 }, (_, i) => Array.from({ length: b.length + 1 }, (_, j) => (i ? (j ? 0 : i) : j)))
  for (let i = 1; i <= a.length; i++)
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1
      d[i]![j] = Math.min(d[i - 1]![j]! + 1, d[i]![j - 1]! + 1, d[i - 1]![j - 1]! + cost)
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i]![j] = Math.min(d[i]![j]!, d[i - 2]![j - 2]! + 1)
    }
  return d[a.length]![b.length]!
}

/** "ana@gmial.com" -> "ana@gmail.com"; vacío si el dominio no parece un error de tecleo. */
export function suggestEmail(value: string): string {
  const [local, domain, extra] = value.trim().toLowerCase().split('@')
  // Con el dominio a medio escribir no se molesta; los reales parecidos (ymail, mail) tampoco
  if (!local || !domain?.includes('.') || extra !== undefined) return ''
  if (DOMAINS.includes(domain) || ['ymail.com', 'mail.com', 'email.com', 'gmx.com'].includes(domain)) return ''
  if (DOMAINS.some((d) => d.startsWith(domain))) return ''
  const match = DOMAINS.find((d) => distance(domain, d) === 1) ?? DOMAINS.find((d) => distance(domain, d) === 2)
  return match ? `${local}@${match}` : ''
}
