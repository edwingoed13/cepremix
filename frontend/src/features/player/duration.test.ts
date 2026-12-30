import { expect, it } from 'vitest'
import { realDuration } from './duration'

it('corrige la duración doble de Safari y respeta las demás', () => {
  expect(realDuration(420.4, 211)).toBe(210.2)
  expect(realDuration(210.2, 211)).toBe(210.2)
  expect(realDuration(300, 211)).toBe(300) // otra edición
  expect(realDuration(420, 0)).toBe(420) // no se sabe cuánto dura
  expect(realDuration(0, 211)).toBe(0)
})
