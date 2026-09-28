import { describe, expect, it, beforeEach } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import {
  OVERVIEW_PREFS_STORAGE_KEY,
  calendarIdAllowed,
  defaultOverviewPrefs,
  rangeDayCount,
  sectionAllowsCompleted,
  useOverviewPrefsStore,
} from '@/stores/overviewPrefs'

describe('overviewPrefs', () => {
  beforeEach(() => {
    localStorage.removeItem(OVERVIEW_PREFS_STORAGE_KEY)
    setActivePinia(createPinia())
  })

  it('默认：日程/待办今天、重要日期近 7 天、不含已完成、三块开启', () => {
    const store = useOverviewPrefsStore()
    expect(store.prefs.events.range).toBe('today')
    expect(store.prefs.tasks.range).toBe('today')
    expect(store.prefs.highlights.range).toBe('near')
    expect(store.prefs.highlights.nearDays).toBe(7)
    expect(store.prefs.events.includeCompleted).toBe(false)
    expect(store.anySectionEnabled).toBe(true)
  })

  it('patch 写入 localStorage；future 强制不含已完成；nearDays 夹紧', () => {
    const store = useOverviewPrefsStore()
    store.patchSection('events', { range: 'future', includeCompleted: true, nearDays: 99 })
    expect(store.prefs.events.range).toBe('future')
    expect(store.prefs.events.includeCompleted).toBe(false)
    expect(store.prefs.events.nearDays).toBe(30)
    const raw = JSON.parse(localStorage.getItem(OVERVIEW_PREFS_STORAGE_KEY) ?? '{}')
    expect(raw.events.range).toBe('future')
  })

  it('rangeDayCount / calendarIdAllowed / sectionAllowsCompleted', () => {
    const section = defaultOverviewPrefs().events
    expect(rangeDayCount({ ...section, range: 'today' })).toBe(1)
    expect(rangeDayCount({ ...section, range: 'near', nearDays: 3 })).toBe(3)
    expect(calendarIdAllowed(2, [])).toBe(true)
    expect(calendarIdAllowed(2, [1, 3])).toBe(false)
    expect(calendarIdAllowed(2, [-1])).toBe(false)
    expect(sectionAllowsCompleted({ ...section, range: 'future', includeCompleted: true })).toBe(
      false,
    )
  })
})
