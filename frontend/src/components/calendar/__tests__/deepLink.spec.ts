import { describe, expect, it } from 'vitest'

import type { EventOccurrenceOut } from '@/api/events'

import { occurrenceEventId } from '../occurrence'
import { rangeCoversAnchorDate, resolveCalendarOverlayDeepLink, resolveEventDeepLink } from '../deepLink'

function occ(overrides: Partial<EventOccurrenceOut> = {}): EventOccurrenceOut {
  return {
    id: 42,
    uid: 'evt-42',
    collection_id: 8,
    recurrence_id: null,
    instance_start: '2026-08-19T09:00:00+00:00',
    instance_end: '2026-08-19T10:00:00+00:00',
    summary: 'Standup',
    status: 'CONFIRMED',
    tags: [],
    etag: '"e1"',
    location: null,
    time_type: 'zoned',
    is_all_day: false,
    tzid: 'UTC',
    is_recurring: false,
    has_alarms: false,
    due: null,
    priority: null,
    percent_complete: null,
    collection_name: 'Work',
    collection_color: null,
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

describe('resolveEventDeepLink', () => {
  it('unhides the target calendar instead of landing on an empty filtered day', () => {
    const target = occ({ collection_id: 8 })
    const result = resolveEventDeepLink({
      eventId: 42,
      anchorDate: '2026-08-19',
      timeZone: 'UTC',
      occurrences: [target],
      isCollectionVisible: (id) => id !== 8,
    })
    expect(result).toEqual({
      status: 'hit',
      occurrence: target,
      revealCollection: true,
    })
  })

  it('does not ask to reveal a calendar that is already visible', () => {
    const target = occ()
    const result = resolveEventDeepLink({
      eventId: 42,
      anchorDate: '2026-08-19',
      timeZone: 'UTC',
      occurrences: [target],
      isCollectionVisible: () => true,
    })
    expect(result.status).toBe('hit')
    if (result.status === 'hit') expect(result.revealCollection).toBe(false)
  })

  it('falls back to miss when the id is gone or not on the anchor day', () => {
    expect(
      resolveEventDeepLink({
        eventId: 42,
        anchorDate: '2026-08-19',
        timeZone: 'UTC',
        occurrences: [],
        isCollectionVisible: () => true,
      }),
    ).toEqual({ status: 'miss' })

    expect(
      resolveEventDeepLink({
        eventId: 99,
        anchorDate: '2026-08-19',
        timeZone: 'UTC',
        occurrences: [occ({ id: 42 })],
        isCollectionVisible: () => true,
      }),
    ).toEqual({ status: 'miss' })

    expect(
      resolveEventDeepLink({
        eventId: 42,
        anchorDate: '2026-08-19',
        timeZone: 'UTC',
        occurrences: [occ({ instance_start: '2026-08-20T09:00:00+00:00' })],
        isCollectionVisible: () => true,
      }),
    ).toEqual({ status: 'miss' })
  })

  it('highlights the occurrence on the anchor day, not every instance of a series', () => {
    const tuesday = occ({
      is_recurring: true,
      recurrence_id: '20260818T090000Z',
      instance_start: '2026-08-18T09:00:00+00:00',
      instance_end: '2026-08-18T10:00:00+00:00',
    })
    const wednesday = occ({
      is_recurring: true,
      recurrence_id: '20260819T090000Z',
      instance_start: '2026-08-19T09:00:00+00:00',
      instance_end: '2026-08-19T10:00:00+00:00',
    })
    const thursday = occ({
      is_recurring: true,
      recurrence_id: '20260820T090000Z',
      instance_start: '2026-08-20T09:00:00+00:00',
      instance_end: '2026-08-20T10:00:00+00:00',
    })

    const result = resolveEventDeepLink({
      eventId: 42,
      anchorDate: '2026-08-19',
      timeZone: 'UTC',
      occurrences: [tuesday, wednesday, thursday],
      isCollectionVisible: () => true,
    })

    expect(result.status).toBe('hit')
    if (result.status !== 'hit') return
    expect(result.occurrence.recurrence_id).toBe('20260819T090000Z')
    expect(occurrenceEventId(result.occurrence)).toBe('42::20260819T090000Z')
    expect(occurrenceEventId(result.occurrence)).not.toBe(occurrenceEventId(tuesday))
    expect(occurrenceEventId(result.occurrence)).not.toBe(occurrenceEventId(thursday))
  })

  it('hits the next civil day in Asia/Shanghai for a UTC evening instance', () => {
    const target = occ({
      instance_start: '2026-08-19T16:30:00.000Z',
      instance_end: '2026-08-19T17:30:00.000Z',
      is_all_day: false,
    })
    const result = resolveEventDeepLink({
      eventId: 42,
      anchorDate: '2026-08-20',
      timeZone: 'Asia/Shanghai',
      occurrences: [target],
      isCollectionVisible: () => true,
    })
    expect(result).toEqual({
      status: 'hit',
      occurrence: target,
      revealCollection: false,
    })
  })

  it('keeps an all-day DATE on that calendar day in America/Los_Angeles', () => {
    const target = occ({
      instance_start: '2026-08-20',
      instance_end: '2026-08-21',
      is_all_day: true,
      time_type: 'date',
    })
    const result = resolveEventDeepLink({
      eventId: 42,
      anchorDate: '2026-08-20',
      timeZone: 'America/Los_Angeles',
      occurrences: [target],
      isCollectionVisible: () => true,
    })
    expect(result.status).toBe('hit')
    if (result.status !== 'hit') return
    expect(result.occurrence).toBe(target)

    expect(
      resolveEventDeepLink({
        eventId: 42,
        anchorDate: '2026-08-19',
        timeZone: 'America/Los_Angeles',
        occurrences: [target],
        isCollectionVisible: () => true,
      }),
    ).toEqual({ status: 'miss' })
  })
})

describe('resolveCalendarOverlayDeepLink', () => {
  it('returns null for missing or invalid calendar ids', () => {
    const visible = () => true
    expect(resolveCalendarOverlayDeepLink({ raw: undefined, isCollectionVisible: visible })).toBeNull()
    expect(resolveCalendarOverlayDeepLink({ raw: '', isCollectionVisible: visible })).toBeNull()
    expect(resolveCalendarOverlayDeepLink({ raw: 'foo', isCollectionVisible: visible })).toBeNull()
    expect(resolveCalendarOverlayDeepLink({ raw: '1.5', isCollectionVisible: visible })).toBeNull()
    expect(resolveCalendarOverlayDeepLink({ raw: '01', isCollectionVisible: visible })).toBeNull()
    expect(resolveCalendarOverlayDeepLink({ raw: '0', isCollectionVisible: visible })).toBeNull()
    expect(resolveCalendarOverlayDeepLink({ raw: '-3', isCollectionVisible: visible })).toBeNull()
    expect(resolveCalendarOverlayDeepLink({ raw: '1e2', isCollectionVisible: visible })).toBeNull()
  })

  it('asks to reveal a hidden calendar without encoding a hide-others rule', () => {
    expect(
      resolveCalendarOverlayDeepLink({
        raw: '8',
        isCollectionVisible: (id) => id !== 8,
      }),
    ).toEqual({ collectionId: 8, reveal: true })
  })

  it('does not ask to reveal a calendar that is already visible', () => {
    expect(
      resolveCalendarOverlayDeepLink({
        raw: '8',
        isCollectionVisible: () => true,
      }),
    ).toEqual({ collectionId: 8, reveal: false })
  })

  it('accepts array query values the same way as event id', () => {
    expect(
      resolveCalendarOverlayDeepLink({
        raw: ['8'],
        isCollectionVisible: () => true,
      }),
    ).toEqual({ collectionId: 8, reveal: false })
  })
})

describe('rangeCoversAnchorDate', () => {
  it('treats FullCalendar activeEnd as exclusive so the URL date is the day in view', () => {
    expect(
      rangeCoversAnchorDate(
        { start: '2026-08-19T00:00:00+08:00', end: '2026-08-20T00:00:00+08:00' },
        '2026-08-19',
        'Asia/Shanghai',
      ),
    ).toBe(true)
    expect(
      rangeCoversAnchorDate(
        { start: '2026-08-17T00:00:00+08:00', end: '2026-08-24T00:00:00+08:00' },
        '2026-08-19',
        'Asia/Shanghai',
      ),
    ).toBe(true)
    expect(
      rangeCoversAnchorDate(
        { start: '2026-08-10T00:00:00+08:00', end: '2026-08-17T00:00:00+08:00' },
        '2026-08-19',
        'Asia/Shanghai',
      ),
    ).toBe(false)
  })
})
