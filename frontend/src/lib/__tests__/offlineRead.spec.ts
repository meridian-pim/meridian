import { describe, expect, it } from 'vitest'

import { readOfflineRequest } from '@/lib/offlineRead'
import type { OfflineSnapshot } from '@/lib/offlineStore'

const snapshot = {
  user: { id: 1, default_tzid: 'Asia/Shanghai' },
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
  timeRecords: [],
  eventDetails: {},
  taskDetails: {},
  contactDetails: {},
} as unknown as OfflineSnapshot

function read(path: string) {
  return readOfflineRequest(new URL(`https://example.test/api/v1${path}`), snapshot)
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
})
