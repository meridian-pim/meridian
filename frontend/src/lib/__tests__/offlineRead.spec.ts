import { describe, expect, it } from 'vitest'

import { readOfflineRequest } from '@/lib/offlineRead'
import type { OfflineSnapshot } from '@/lib/offlineStore'

const snapshot = {
  user: { id: 1, default_tzid: 'Asia/Shanghai' },
  eventWindow: { start: '2026-11-07T16:00:00Z', end: '2026-11-10T16:00:00Z' },
  taskWindow: { start: '2026-11-07T16:00:00Z', end: '2026-11-10T16:00:00Z' },
  timeWindow: { start: '2026-11-08T00:00:00Z', end: '2026-11-09T00:00:00Z' },
  events: [
    {
      id: 1,
      collection_id: 1,
      instance_start: '2026-11-08',
      instance_end: '2026-11-09',
      summary: 'All day',
      tags: ['study'],
      priority: 2,
    },
    {
      id: 2,
      collection_id: 2,
      instance_start: '2026-11-08T04:00:00Z',
      instance_end: '2026-11-08T05:00:00Z',
      summary: 'Other',
      tags: [],
      priority: null,
    },
  ],
  tasks: [],
  contacts: [],
  highlights: [],
  timeRecords: [
    {
      id: 1,
      description: 'Read #study #focus',
      started_at: '2026-11-08T00:00:00Z',
      ended_at: '2026-11-08T01:00:00Z',
      linked_resource_id: 9,
      linked_component_type: 'VEVENT',
      linked_summary: 'Standup',
    },
  ],
  eventDetails: {},
  taskDetails: {},
  contactDetails: {},
} as unknown as OfflineSnapshot

function read(path: string, data: OfflineSnapshot = snapshot) {
  return readOfflineRequest(new URL(`https://example.test/api/v1${path}`), data)
}

describe('offline snapshot selection', () => {
  it('filters occurrences by collection, priority and civil-date overlap', () => {
    const result = read(
      '/events?start=2026-11-07T16:00:00Z&end=2026-11-08T16:00:00Z&calendars=1&priority=high',
    )
    expect(result.found).toBe(true)
    if (result.found)
      expect(result.value).toEqual({ items: [snapshot.events[0]], next_cursor: null })
  })

  it('does not fabricate missing detail or unsupported requests', () => {
    expect(read('/contacts/7')).toEqual({ found: false })
    expect(read('/events?cursor=server-token')).toEqual({ found: false })
    expect(read('/admin/users')).toEqual({ found: false })
  })

  it('only answers event ranges fully contained in the downloaded window', () => {
    expect(
      read('/events?start=2026-11-07T16:00:00Z&end=2026-11-08T16:00:00Z').found,
    ).toBe(true)
    expect(
      read('/events?start=2026-11-07T15:59:00Z&end=2026-11-08T16:00:00Z'),
    ).toEqual({ found: false })
    expect(
      read('/events?start=2026-11-10T16:00:00Z&end=2026-11-11T16:00:00Z'),
    ).toEqual({ found: false })
  })

  it('only answers task queries with an explicit fully cached range', () => {
    expect(read('/tasks?view=all&start=2026-11-08T00:00:00Z&end=2026-11-09T00:00:00Z').found).toBe(
      true,
    )
    expect(
      read('/tasks?view=all&start=2026-11-07T15:59:00Z&end=2026-11-08T16:00:00Z'),
    ).toEqual({ found: false })
    expect(
      read('/tasks?view=all&start=2026-11-10T16:00:00Z&end=2026-11-11T16:00:00Z'),
    ).toEqual({ found: false })
    expect(read('/tasks?view=upcoming')).toEqual({ found: false })
  })

  it('computes an offline time-record summary from overlaps and tags', () => {
    const result = read(
      '/time-records/summary?start=2026-11-08T00:30:00Z&end=2026-11-08T02:00:00Z',
    )

    expect(result).toEqual({
      found: true,
      value: {
        start: '2026-11-08T00:30:00Z',
        end: '2026-11-08T02:00:00Z',
        total_seconds: 1800,
        running_count: 0,
        by_tag: [
          { name: 'focus', seconds: 1800 },
          { name: 'study', seconds: 1800 },
        ],
        by_link: [
          {
            resource_id: 9,
            summary: 'Standup',
            component_type: 'VEVENT',
            seconds: 1800,
          },
        ],
      },
    })
  })

  it('does not answer time queries outside the downloaded window', () => {
    expect(
      read('/time-records/summary?start=2026-11-09T00:00:00Z&end=2026-11-10T00:00:00Z'),
    ).toEqual({ found: false })
    expect(read('/time-records?start=2026-11-07T00:00:00Z&end=2026-11-08T00:00:00Z')).toEqual({
      found: false,
    })
  })
})
