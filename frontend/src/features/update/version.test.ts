import { expect, it } from 'vitest'
import { buildId } from './version'

it('lee la versión del index.html', () => {
  expect(buildId('<script type="module" crossorigin src="/assets/index-B2AD_h-A.js"></script>')).toBe('/assets/index-B2AD_h-A.js')
  expect(buildId('<h1>502 Bad Gateway</h1>')).toBe('')
})
