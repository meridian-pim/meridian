import { describe, expect, it } from 'vitest'

import {
  hasVisibleLineChanges,
  latestVersion,
  lineDiff,
  previousVersion,
  rawPair,
  unfoldCalendarText,
  visibleChangedLines,
} from '@/components/history/diff'

const OLD = `BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTAMP:20260821T054000Z
SUMMARY:old title
END:VEVENT
END:VCALENDAR`

const NEW = `BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTAMP:20260821T054100Z
SUMMARY:111
END:VEVENT
END:VCALENDAR`

describe('history diff helpers', () => {
  it('unfolds folded iCalendar lines', () => {
    expect(unfoldCalendarText('SUMMARY:hello\r\n  world')).toBe('SUMMARY:hello world')
  })

  it('picks the latest and previous versions', () => {
    const items = [{ version: 1 }, { version: 3 }, { version: 2 }]
    expect(latestVersion(items)?.version).toBe(3)
    expect(previousVersion(items, 3)?.version).toBe(2)
    expect(previousVersion(items, 1)).toBeUndefined()
  })

  it('diffs title changes and ignores timestamp-only noise', () => {
    const hunks = lineDiff(OLD, NEW)
    expect(visibleChangedLines(hunks)).toEqual([
      { op: 'del', text: 'SUMMARY:old title' },
      { op: 'add', text: 'SUMMARY:111' },
    ])
    expect(hasVisibleLineChanges(lineDiff(OLD, OLD.replace('054000Z', '054100Z')))).toBe(false)
  })

  it('pairs raw_data of the selected version with the previous one', () => {
    const pair = rawPair(
      [
        {
          version: 1,
          raw_data: OLD,
          change_type: 'create',
          source: 'rest',
          actor_type: 'user',
          actor_id: 1,
          client_info: null,
          etag: null,
          restored_from: null,
          created_at: null,
        },
        {
          version: 2,
          raw_data: NEW,
          change_type: 'update',
          source: 'rest',
          actor_type: 'user',
          actor_id: 1,
          client_info: null,
          etag: null,
          restored_from: null,
          created_at: null,
        },
      ],
      2,
    )
    expect(pair).toEqual({ oldRaw: OLD, newRaw: NEW })
  })
})
