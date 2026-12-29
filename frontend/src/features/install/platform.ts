/** Cómo se instala la app en cada navegador cuando este no ofrece su propio botón. */
export interface InstallGuide {
  title: string
  steps: string[]
  /** Dirección a la que hay que ir antes (p. ej. la web con https). */
  url?: string
  /** Falso cuando este navegador no puede instalar: se explica en Perfil, pero no se insiste. */
  possible: boolean
}
export interface Browser {
  ua: string
  touchPoints: number
  /** Las apps web solo se instalan desde https o localhost. */
  secure: boolean
}
const PUBLIC_URL = 'https://music.cepreuna.info'

export function installGuide({ ua, touchPoints, secure }: Browser): InstallGuide {
  // El iPad se presenta como un Mac; se distingue porque es táctil
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && touchPoints > 1)
  const android = /Android/.test(ua)
  const embedded = /FBAN|FBAV|FB_IAB|Instagram|TikTok|musical_ly|Line\/|; wv\)/.test(ua)

  if (!secure)
    return {
      title: 'Ábrela desde la web segura',
      steps: ['Desde esta dirección el navegador no permite instalar.', 'Entra en music.cepreuna.info e instálala desde ahí.'],
      url: PUBLIC_URL,
      possible: true,
    }
  if (embedded)
    return {
      title: ios ? 'Ábrela en Safari' : 'Ábrela en tu navegador',
      steps: ['Estás dentro de otra app y desde aquí no se puede instalar.', `Abre el menú ··· y elige «Abrir en ${ios ? 'Safari' : 'el navegador'}».`],
      possible: true,
    }
  if (ios)
    return {
      title: 'Instalar en tu ' + (/iPhone|iPod/.test(ua) ? 'iPhone' : 'iPad'),
      steps: ['Toca Compartir (el cuadrado con una flecha). Si no lo ves, está dentro de ···', 'Elige «Agregar a inicio» o «Añadir a pantalla de inicio».', 'Confirma con «Agregar» o «Añadir».'],
      possible: true,
    }
  if (android)
    return {
      title: 'Instalar en tu Android',
      steps: ['Abre el menú del navegador (⋮ o ≡).', 'Elige «Instalar app», «Añadir a» o «Agregar a pantalla de inicio».', 'Confirma con «Instalar» o «Añadir».'],
      possible: true,
    }
  if (/Firefox\//.test(ua))
    return {
      title: 'Instalar desde Firefox',
      steps: /Windows/.test(ua)
        ? ['Busca el icono de aplicación web al final de la barra de direcciones y púlsalo: queda en la barra de tareas.', 'Si no aparece, actualiza Firefox o abre esta página en Chrome o Edge.']
        : ['Firefox no instala aplicaciones web en este sistema.', 'Abre esta página en Chrome o Edge para instalarla.'],
      possible: /Windows/.test(ua),
    }
  if (/Macintosh/.test(ua) && /Safari\//.test(ua) && !/Chrome|Chromium|Edg\//.test(ua))
    return {
      title: 'Instalar en tu Mac',
      steps: ['En la barra de menús, abre Archivo.', 'Elige «Añadir al Dock» o «Agregar al Dock».', 'Hace falta Safari 17 o posterior.'],
      possible: true,
    }
  return {
    title: 'Instalar en tu computadora',
    steps: ['Pulsa el icono de instalar al final de la barra de direcciones.', 'Si no aparece, abre el menú del navegador y busca «Instalar CEPREMIX» o «Aplicaciones».'],
    possible: true,
  }
}
