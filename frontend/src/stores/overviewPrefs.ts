import { defineStore } from 'pinia'
import { computed } from 'vue'

import { accountPreferenceKey, useAccountPreference } from '@/lib/accountPreferences'

/** 今日页区块显示范围。 */
export type OverviewRangeMode = 'today' | 'near' | 'future'

export interface OverviewSectionPrefs {
  enabled: boolean
  range: OverviewRangeMode
  /** range === 'near' 时使用；夹在 1–30。 */
  nearDays: number
  /** 仅 today / near 有效；future 强制不含已完成。 */
  includeCompleted: boolean
  /** 空 = 全选。重要日期忽略此字段。 */
  calendarIds: number[]
}

export interface OverviewPrefsState {
  events: OverviewSectionPrefs
  tasks: OverviewSectionPrefs
  highlights: OverviewSectionPrefs
}

export const OVERVIEW_PREFS_STORAGE_KEY = 'meridian.overviewPrefs'

/** 「未来全部」查询窗口（天），避免无界请求。 */
export const OVERVIEW_FUTURE_DAYS = 365

const DEFAULT_NEAR_DAYS = 7

function clampNearDays(value: unknown): number {
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n)) return DEFAULT_NEAR_DAYS
  return Math.min(30, Math.max(1, Math.round(n)))
}

function normalizeCalendarIds(value: unknown): number[] {
  if (!Array.isArray(value)) return []
  if (value.length === 1 && value[0] === -1) return [-1]
  const seen = new Set<number>()
  const out: number[] = []
  for (const raw of value) {
    const n = typeof raw === 'number' ? raw : Number(raw)
    if (!Number.isInteger(n) || n <= 0 || seen.has(n)) continue
    seen.add(n)
    out.push(n)
  }
  return out.sort((a, b) => a - b)
}

function normalizeRange(value: unknown): OverviewRangeMode {
  if (value === 'today' || value === 'near' || value === 'future') return value
  return 'today'
}

function normalizeSection(
  raw: unknown,
  defaults: OverviewSectionPrefs,
): OverviewSectionPrefs {
  if (!raw || typeof raw !== 'object') return { ...defaults, calendarIds: [...defaults.calendarIds] }
  const obj = raw as Record<string, unknown>
  const range = normalizeRange(obj.range ?? defaults.range)
  return {
    enabled: typeof obj.enabled === 'boolean' ? obj.enabled : defaults.enabled,
    range,
    nearDays: clampNearDays(obj.nearDays ?? defaults.nearDays),
    includeCompleted:
      range === 'future'
        ? false
        : typeof obj.includeCompleted === 'boolean'
          ? obj.includeCompleted
          : defaults.includeCompleted,
    calendarIds: normalizeCalendarIds(obj.calendarIds ?? defaults.calendarIds),
  }
}

export function defaultOverviewPrefs(): OverviewPrefsState {
  return {
    events: {
      enabled: true,
      range: 'today',
      nearDays: DEFAULT_NEAR_DAYS,
      includeCompleted: false,
      calendarIds: [],
    },
    tasks: {
      enabled: true,
      range: 'today',
      nearDays: DEFAULT_NEAR_DAYS,
      includeCompleted: false,
      calendarIds: [],
    },
    highlights: {
      enabled: true,
      range: 'near',
      nearDays: DEFAULT_NEAR_DAYS,
      includeCompleted: false,
      calendarIds: [],
    },
  }
}

function readPrefs(): OverviewPrefsState {
  const defaults = defaultOverviewPrefs()
  try {
    const raw = localStorage.getItem(accountPreferenceKey(OVERVIEW_PREFS_STORAGE_KEY))
    if (!raw) return defaults
    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return defaults
    const obj = parsed as Record<string, unknown>
    return {
      events: normalizeSection(obj.events, defaults.events),
      tasks: normalizeSection(obj.tasks, defaults.tasks),
      highlights: normalizeSection(obj.highlights, defaults.highlights),
    }
  } catch {
    return defaults
  }
}

function writePrefs(state: OverviewPrefsState): void {
  localStorage.setItem(accountPreferenceKey(OVERVIEW_PREFS_STORAGE_KEY), JSON.stringify(state))
}

/** 区间对应向前看的天数（含今天为第 1 天）。 */
export function rangeDayCount(section: OverviewSectionPrefs): number {
  if (section.range === 'today') return 1
  if (section.range === 'near') return clampNearDays(section.nearDays)
  return OVERVIEW_FUTURE_DAYS
}

export function sectionAllowsCompleted(section: OverviewSectionPrefs): boolean {
  return section.range !== 'future' && section.includeCompleted
}

export function calendarIdAllowed(
  collectionId: number,
  selectedIds: readonly number[],
): boolean {
  if (selectedIds.length === 0) return true
  if (selectedIds.length === 1 && selectedIds[0] === -1) return false
  return selectedIds.includes(collectionId)
}

/** 空 = 全选；`[-1]` = 全不选。 */
export function normalizeCalendarSelection(
  ids: number[],
  allIds: readonly number[],
): number[] {
  if (ids.length === 0) return []
  if (ids.length === 1 && ids[0] === -1) return [-1]
  const allowed = new Set(allIds)
  const next = ids.filter((id) => id > 0 && allowed.has(id)).sort((a, b) => a - b)
  if (next.length === 0) return [-1]
  if (allIds.length > 0 && next.length === allIds.length) return []
  return next
}

export const useOverviewPrefsStore = defineStore('overviewPrefs', () => {
  const prefs = useAccountPreference(readPrefs)

  const anySectionEnabled = computed(
    () =>
      prefs.value.events.enabled ||
      prefs.value.tasks.enabled ||
      prefs.value.highlights.enabled,
  )

  function persist(): void {
    writePrefs(prefs.value)
  }

  function patchSection<K extends keyof OverviewPrefsState>(
    key: K,
    patch: Partial<OverviewSectionPrefs>,
  ): void {
    const current = prefs.value[key]
    const nextRange = patch.range ?? current.range
    prefs.value = {
      ...prefs.value,
      [key]: normalizeSection(
        {
          ...current,
          ...patch,
          range: nextRange,
          includeCompleted:
            nextRange === 'future' ? false : (patch.includeCompleted ?? current.includeCompleted),
        },
        defaultOverviewPrefs()[key],
      ),
    }
    persist()
  }

  function replaceAll(next: OverviewPrefsState): void {
    const defaults = defaultOverviewPrefs()
    prefs.value = {
      events: normalizeSection(next.events, defaults.events),
      tasks: normalizeSection(next.tasks, defaults.tasks),
      highlights: normalizeSection(next.highlights, defaults.highlights),
    }
    persist()
  }

  return { prefs, anySectionEnabled, patchSection, replaceAll }
})
