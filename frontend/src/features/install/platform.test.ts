import { describe, expect, it } from 'vitest'
import { installGuide } from './platform'

const guide = (ua: string, touchPoints = 0, secure = true) => installGuide({ ua, touchPoints, secure })
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko)'

describe('guía para instalar', () => {
  it('distingue cada navegador', () => {
    const cases: [string, number, string][] = [
      ['Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile Safari/604.1', 5, 'iPhone'],
      ['Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 CriOS/130 Mobile Safari/604.1', 5, 'iPhone'],
      [`${MAC} Version/18.0 Safari/605.1.15`, 5, 'iPad'],
      [`${MAC} Version/18.0 Safari/605.1.15`, 0, 'Mac'],
      [`${MAC} Chrome/130.0 Safari/537.36`, 0, 'computadora'],
      ['Mozilla/5.0 (Android 14; Mobile; rv:130.0) Gecko/130.0 Firefox/130.0', 5, 'Android'],
      ['Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:145.0) Gecko/20100101 Firefox/145.0', 0, 'Firefox'],
      ['Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/130 Safari/537.36 Edg/130', 0, 'computadora'],
      ['Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Instagram 300', 5, 'Safari'],
      ['Mozilla/5.0 (Linux; Android 14; SM-A54; wv) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36 [FBAN/FB4A]', 5, 'navegador'],
    ]
    for (const [ua, touch, expected] of cases) expect(guide(ua, touch).title, ua).toContain(expected)
  })
  it('manda a la web segura desde una dirección sin https', () => {
    expect(guide('Chrome/130', 0, false).url).toBe('https://music.cepreuna.info')
  })
  it('no insiste donde no se puede instalar', () => {
    expect(guide('Mozilla/5.0 (X11; Linux x86_64; rv:145.0) Gecko/20100101 Firefox/145.0').possible).toBe(false)
  })
})
