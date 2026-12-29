import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  CALENDAR_TIME_RECORDS_STORAGE_KEY,
  CALENDAR_TASKS_STORAGE_KEY,
  MOTION_LEVEL_STORAGE_KEY,
  THEME_STORAGE_KEY,
  useUiStore,
} from '@/stores/ui'

describe('ui theme store', () => {
  const listeners = new Set<(event: MediaQueryListEvent) => void>()
  let matches = false
  const originalMatchMedia = window.matchMedia

  beforeEach(() => {
    matches = false
    listeners.clear()
    setActivePinia(createPinia())
    window.matchMedia = vi.fn((query: string) => ({
      get matches() {
        return matches
      },
      media: query,
      onchange: null,
      addEventListener: (_event: string, cb: EventListenerOrEventListenerObject) => {
        if (query.includes('color-scheme') && typeof cb === 'function')
          listeners.add(cb as (event: MediaQueryListEvent) => void)
      },
      removeEventListener: (_event: string, cb: EventListenerOrEventListenerObject) => {
        if (typeof cb === 'function') listeners.delete(cb as (event: MediaQueryListEvent) => void)
      },
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia
  })

  afterEach(() => {
    window.matchMedia = originalMatchMedia
  })

  it('auto 模式会跟随 matchMedia change', () => {
    const store = useUiStore()
    store.setTheme('auto')
    store.startThemeSync()
    expect(document.documentElement.classList.contains('dark')).toBe(false)

    matches = true
    for (const listener of listeners) {
      listener({ matches: true } as MediaQueryListEvent)
    }
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('auto')
  })

  it('手动浅色不跟随系统', () => {
    const store = useUiStore()
    store.setTheme('light')
    store.startThemeSync()
    expect(listeners.size).toBe(0)

    matches = true
    for (const listener of listeners) {
      listener({ matches: true } as MediaQueryListEvent)
    }
    expect(document.documentElement.classList.contains('dark')).toBe(false)
  })

  it('previewTheme 不写 localStorage，setTheme 会写', () => {
    const store = useUiStore()
    store.previewTheme('dark')
    expect(store.theme).toBe('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBeNull()

    store.setTheme('light')
    expect(store.theme).toBe('light')
    expect(document.documentElement.classList.contains('dark')).toBe(false)
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')
  })
})

describe('ui calendarShowTasks', () => {
  beforeEach(() => {
    localStorage.removeItem(CALENDAR_TASKS_STORAGE_KEY)
    setActivePinia(createPinia())
  })

  it('默认显示待办和工时，尊重已保存的隐藏偏好', () => {
    expect(useUiStore().calendarShowTasks).toBe(true)
    expect(useUiStore().calendarShowTimeRecords).toBe(true)
    localStorage.setItem(CALENDAR_TIME_RECORDS_STORAGE_KEY, 'false')
    localStorage.setItem(CALENDAR_TASKS_STORAGE_KEY, 'true')
    setActivePinia(createPinia())
    expect(useUiStore().calendarShowTasks).toBe(true)
    expect(useUiStore().calendarShowTimeRecords).toBe(false)
  })

  it('setCalendarShowTasks 写入 localStorage', () => {
    const store = useUiStore()
    store.setCalendarShowTasks(true)
    expect(localStorage.getItem(CALENDAR_TASKS_STORAGE_KEY)).toBe('true')
    store.setCalendarShowTasks(false)
    expect(localStorage.getItem(CALENDAR_TASKS_STORAGE_KEY)).toBe('false')
    expect(store.calendarShowTasks).toBe(false)
  })
})

describe('ui motion', () => {
  afterEach(() => {
    localStorage.removeItem(MOTION_LEVEL_STORAGE_KEY)
    delete document.documentElement.dataset.motionLevel
    vi.unstubAllGlobals()
  })

  it('沿用旧 minimal，系统减少动效优先且不改写所选档位', () => {
    const preference = new EventTarget()
    const media = Object.assign(preference, { matches: false })
    vi.stubGlobal('matchMedia', () => media)
    localStorage.removeItem(MOTION_LEVEL_STORAGE_KEY)
    setActivePinia(createPinia())
    expect(useUiStore().motionLevel).toBe('balanced')
    useUiStore().$dispose()
    localStorage.setItem(MOTION_LEVEL_STORAGE_KEY, 'minimal')
    setActivePinia(createPinia())
    const store = useUiStore()
    store.startThemeSync()
    expect(document.documentElement.dataset.motionLevel).toBe('minimal')
    store.setMotionLevel('expressive')
    for (const matches of [true, false]) {
      media.matches = matches
      media.dispatchEvent(Object.assign(new Event('change'), { matches }))
      expect(document.documentElement.dataset.motionLevel).toBe(matches ? 'minimal' : 'expressive')
      expect(localStorage.getItem(MOTION_LEVEL_STORAGE_KEY)).toBe('expressive')
    }
    store.$dispose()
  })
})
