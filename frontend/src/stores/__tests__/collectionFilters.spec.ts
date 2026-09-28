import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import {
  CALENDAR_FILTER_STORAGE_KEY,
  useCalendarFilterStore,
} from '@/stores/calendarFilter'
import {
  ADDRESSBOOK_FILTER_STORAGE_KEY,
  useAddressbookFilterStore,
} from '@/stores/addressbookFilter'

describe('calendarFilter store', () => {
  beforeEach(() => {
    localStorage.removeItem(CALENDAR_FILTER_STORAGE_KEY)
    setActivePinia(createPinia())
  })

  it('默认全可见，隐藏写入 localStorage', () => {
    const store = useCalendarFilterStore()
    expect(store.isVisible(1)).toBe(true)
    store.setVisible(1, false)
    expect(store.isVisible(1)).toBe(false)
    expect(JSON.parse(localStorage.getItem(CALENDAR_FILTER_STORAGE_KEY) ?? '[]')).toEqual([1])
  })

  it('从 localStorage 恢复 hiddenIds', () => {
    localStorage.setItem(CALENDAR_FILTER_STORAGE_KEY, JSON.stringify([2, 5]))
    setActivePinia(createPinia())
    const store = useCalendarFilterStore()
    expect(store.isVisible(2)).toBe(false)
    expect(store.isVisible(5)).toBe(false)
    expect(store.isVisible(1)).toBe(true)
  })

  it('setAllVisible 全选 / 全不选与 indeterminate', () => {
    const store = useCalendarFilterStore()
    const ids = [1, 2, 3]
    expect(store.visibilityState(ids)).toBe(true)
    store.setAllVisible(ids, false)
    expect(store.visibilityState(ids)).toBe(false)
    expect(JSON.parse(localStorage.getItem(CALENDAR_FILTER_STORAGE_KEY) ?? '[]')).toEqual([1, 2, 3])
    store.setVisible(2, true)
    expect(store.visibilityState(ids)).toBe('indeterminate')
    store.setAllVisible(ids, true)
    expect(store.visibilityState(ids)).toBe(true)
    expect(store.hiddenIds).toEqual([])
  })

  it('坏 JSON 当空列表', () => {
    localStorage.setItem(CALENDAR_FILTER_STORAGE_KEY, '{not-json')
    setActivePinia(createPinia())
    expect(useCalendarFilterStore().hiddenIds).toEqual([])
  })
})

describe('addressbookFilter store', () => {
  beforeEach(() => {
    localStorage.removeItem(ADDRESSBOOK_FILTER_STORAGE_KEY)
    setActivePinia(createPinia())
  })

  it('与日历 key 分开持久化', () => {
    const calendars = useCalendarFilterStore()
    const books = useAddressbookFilterStore()
    calendars.setVisible(1, false)
    books.setVisible(1, false)
    expect(JSON.parse(localStorage.getItem(CALENDAR_FILTER_STORAGE_KEY) ?? '[]')).toEqual([1])
    expect(JSON.parse(localStorage.getItem(ADDRESSBOOK_FILTER_STORAGE_KEY) ?? '[]')).toEqual([1])
    expect(calendars.isVisible(1)).toBe(false)
    expect(books.isVisible(1)).toBe(false)
  })
})
