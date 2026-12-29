import { createHash } from 'node:crypto'
import { readdir, readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { dirname, join, relative, sep } from 'node:path'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const dist = join(root, 'dist')
const assets = join(dist, 'assets')

async function files(dir) {
  const entries = await readdir(dir, { withFileTypes: true })
  const nested = await Promise.all(entries.map((entry) => {
    const path = join(dir, entry.name)
    return entry.isDirectory() ? files(path) : [path]
  }))
  return nested.flat()
}

const assetUrls = (await files(assets))
  .map((path) => '/' + relative(dist, path).split(sep).join('/'))
  .sort()
const precache = ['/', '/favicon.svg', '/icon.svg', '/icon-192.png', '/icon-512.png', '/artwork-placeholder.svg', '/manifest.webmanifest', ...assetUrls]
// El contenido también cuenta: un icono cambiado con el mismo nombre debe renovar la caché
const hash = createHash('sha256')
for (const url of precache) {
  hash.update(url).update(await readFile(join(dist, url === '/' ? 'index.html' : url)))
}
const version = hash.digest('hex').slice(0, 12)
const source = await readFile(join(root, 'public', 'sw.js'), 'utf8')
const output = source
  .replace("const CACHE = 'cepremix-shell-dev'", `const CACHE = 'cepremix-shell-${version}'`)
  .replace(/const PRECACHE = \/\* build:precache \*\/ \[[^\n]*\]/,
    `const PRECACHE = ${JSON.stringify(precache)}`)
if (output === source || output.includes('build:precache')) {
  throw new Error('No se pudo generar la lista offline del service worker')
}
await writeFile(join(dist, 'sw.js'), output)
console.log(`PWA: ${precache.length} archivos de interfaz listos para usar sin conexión`)
