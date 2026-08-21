import { describe, expect, it } from 'vitest'

import {
  eventFormTimesForAllDay,
  exclusiveEndToInclusive,
  inclusiveEndToExclusive,
} from '../eventTime'

describe('all-day exclusive / inclusive ends', () => {
  it('round-trips a single day', () => {
    expect(exclusiveEndToInclusive('2026-08-22', true)).toBe('2026-08-21')
    expect(inclusiveEndToExclusive('2026-08-21', true)).toBe('2026-08-22')
  })

  it('round-trips a two-day span', () => {
    expect(exclusiveEndToInclusive('2026-08-23', true)).toBe('2026-08-22')
    expect(inclusiveEndToExclusive('2026-08-22', true)).toBe('2026-08-23')
  })

  it('leaves timed values unchanged', () => {
    expect(exclusiveEndToInclusive('2026-08-21T10:00', false)).toBe('2026-08-21T10:00')
    expect(inclusiveEndToExclusive('2026-08-21T10:00', false)).toBe('2026-08-21T10:00')
  })
})

describe('eventFormTimesForAllDay', () => {
  it('datetime-local → date keeps the civil day', () => {
    expect(eventFormTimesForAllDay('2026-08-21T14:30', '2026-08-21T16:00', true)).toEqual({
      start: '2026-08-21',
      end: '2026-08-21',
    })
  })

  it('date → datetime-local fills 09:00–10:00', () => {
    expect(eventFormTimesForAllDay('2026-08-21', '2026-08-21', false)).toEqual({
      start: '2026-08-21T09:00',
      end: '2026-08-21T10:00',
    })
  })

  it('date → datetime-local can restore a previous clock', () => {
    expect(
      eventFormTimesForAllDay('2026-08-21', '2026-08-22', false, {
        start: '14:30',
        end: '16:00',
      }),
    ).toEqual({
      start: '2026-08-21T14:30',
      end: '2026-08-22T16:00',
    })
  })

  it('leaves empty fields empty', () => {
    expect(eventFormTimesForAllDay('', '', true)).toEqual({ start: '', end: '' })
    expect(eventFormTimesForAllDay('', '', false)).toEqual({ start: '', end: '' })
  })
})
