import { defineStore } from 'pinia'

import { accountPreferenceKey, useAccountPreference } from '@/lib/accountPreferences'

/**
 * 侧栏勾选哪些日历叠加显示。UI 偏好，持久化到 localStorage（docs/11 §11）。
 */
export const CALENDAR_FILTER_STORAGE_KEY = 'meridian.calendarHiddenIds'

function readHiddenIds(): number[] {
  try {
    const raw = localStorage.getItem(accountPreferenceKey(CALENDAR_FILTER_STORAGE_KEY))
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter((id): id is number => typeof id === 'number' && Number.isInteger(id) && id > 0)
  } catch {
    return []
  }
}

function writeHiddenIds(ids: number[]): void {
  localStorage.setItem(accountPreferenceKey(CALENDAR_FILTER_STORAGE_KEY), JSON.stringify(ids))
}

export const useCalendarFilterStore = defineStore('calendarFilter', () => {
  const hiddenIds = useAccountPreference(readHiddenIds)

  function isVisible(id: number): boolean {
    return !hiddenIds.value.includes(id)
  }

  function setVisible(id: number, visible: boolean): void {
    if (visible) {
      hiddenIds.value = hiddenIds.value.filter((item) => item !== id)
    } else if (!hiddenIds.value.includes(id)) {
      hiddenIds.value = [...hiddenIds.value, id]
    }
    writeHiddenIds(hiddenIds.value)
  }

  function toggle(id: number): void {
    setVisible(id, !isVisible(id))
  }

  /** `ids` 为当前侧栏列出的集合；visible=true 全选，false 全不选。 */
  function setAllVisible(ids: number[], visible: boolean): void {
    if (visible) {
      const remove = new Set(ids)
      hiddenIds.value = hiddenIds.value.filter((id) => !remove.has(id))
    } else {
      const next = new Set(hiddenIds.value)
      for (const id of ids) next.add(id)
      hiddenIds.value = [...next].sort((a, b) => a - b)
    }
    writeHiddenIds(hiddenIds.value)
  }

  function visibilityState(ids: number[]): boolean | 'indeterminate' {
    if (ids.length === 0) return true
    let visibleCount = 0
    for (const id of ids) {
      if (isVisible(id)) visibleCount += 1
    }
    if (visibleCount === 0) return false
    if (visibleCount === ids.length) return true
    return 'indeterminate'
  }

  return { hiddenIds, isVisible, setVisible, toggle, setAllVisible, visibilityState }
})
