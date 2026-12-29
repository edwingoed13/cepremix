import { describe, expect, it } from 'vitest'
import { isEmail, isUsername, passwordRules, suggestEmail } from './register-rules'

const valid = (password: string, username = 'anaperez', email = 'ana.p@gmail.com') =>
  passwordRules(password, username, email).every((r) => r.ok)

describe('reglas de registro', () => {
  it('valida correos', () => {
    for (const ok of ['ana@gmail.com', ' Ana.Perez+x@CEPREUNA.info ', 'a@b.edu.pe']) expect(isEmail(ok), ok).toBe(true)
    for (const bad of ['', 'ana', 'ana@', 'ana@gmail', 'a b@x.com', 'ana..p@x.com', '.ana@x.com', 'a@-x.com', 'a@x.com\nBcc:b@x.com', 'a@@x.com'])
      expect(isEmail(bad), bad).toBe(false)
  })
  it('valida usuarios', () => {
    expect(isUsername('ana_p-1.x')).toBe(true)
    for (const bad of ['an', 'ana perez', 'josé', 'a@b', 'x'.repeat(25)]) expect(isUsername(bad), bad).toBe(false)
  })
  it('exige una contraseña razonable', () => {
    expect(valid('musica88')).toBe(true)
    for (const bad of ['', 'corta1', 'sololetras', '1234567890', 'AnaPerez99', 'a1'.repeat(37)]) expect(valid(bad), bad).toBe(false)
  })
  it('sugiere el dominio solo cuando parece un error', () => {
    expect(suggestEmail('ana@gmial.com')).toBe('ana@gmail.com')
    expect(suggestEmail('ana@gmail.con')).toBe('ana@gmail.com')
    expect(suggestEmail('ana@hotmal.com')).toBe('ana@hotmail.com')
    for (const fine of ['ana@gmail.com', 'ana@gmail.co', 'ana@cepreuna.info', 'ana@ymail.com', 'ana', 'ana@unap.edu.pe'])
      expect(suggestEmail(fine), fine).toBe('')
  })
})
