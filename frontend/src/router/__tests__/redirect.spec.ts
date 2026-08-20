import { describe, expect, it } from 'vitest'

import { safeRedirectPath } from '@/router/redirect'

describe('safeRedirectPath', () => {
  it('拒绝外链、login 与 setup', () => {
    expect(safeRedirectPath('https://evil.example')).toBe('/app')
    expect(safeRedirectPath('//evil')).toBe('/app')
    expect(safeRedirectPath('/login')).toBe('/app')
    expect(safeRedirectPath('/setup')).toBe('/app')
    expect(safeRedirectPath('/app/calendar')).toBe('/app/calendar')
  })
})
