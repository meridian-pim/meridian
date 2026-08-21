import { describe, expect, it } from 'vitest'

import { nextHighlightYmd } from '@/components/contacts/highlightDate'

describe('nextHighlightYmd', () => {
  it('past this year → next year', () => {
    expect(nextHighlightYmd(3, 15, '2026-08-21')).toBe('2027-03-15')
  })

  it('future this year stays', () => {
    expect(nextHighlightYmd(12, 25, '2026-08-21')).toBe('2026-12-25')
  })

  it('Feb 29 non-leap → Feb 28', () => {
    expect(nextHighlightYmd(2, 29, '2026-01-15')).toBe('2026-02-28')
    expect(nextHighlightYmd(2, 29, '2026-03-01')).toBe('2027-02-28')
    expect(nextHighlightYmd(2, 29, '2024-01-15')).toBe('2024-02-29')
  })
})
