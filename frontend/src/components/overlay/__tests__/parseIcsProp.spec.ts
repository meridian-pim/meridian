import { describe, expect, it } from 'vitest'

import { parseIcsProp } from '@/components/overlay/parseIcsProp'

describe('parseIcsProp', () => {
  it('reads plain SUMMARY', () => {
    const raw = 'BEGIN:VEVENT\nSUMMARY:Hello\nEND:VEVENT'
    expect(parseIcsProp(raw, 'SUMMARY')).toBe('Hello')
  })

  it('reads PARAM and unfolded lines', () => {
    const raw = 'BEGIN:VEVENT\r\nSUMMARY;LANGUAGE=en:Hel\r\n lo\\, world\r\nLOCATION:Room 1\r\nEND:VEVENT'
    expect(parseIcsProp(raw, 'SUMMARY')).toBe('Hello, world')
    expect(parseIcsProp(raw, 'LOCATION')).toBe('Room 1')
  })

  it('returns null when missing', () => {
    expect(parseIcsProp('BEGIN:VEVENT\nEND:VEVENT', 'DESCRIPTION')).toBeNull()
  })
})
