import { usePreferredReducedMotion } from '@vueuse/core'
import { defineStore } from 'pinia'
import { computed, onScopeDispose, ref, watch } from 'vue'

import { accountPreferenceKey, useAccountPreference } from '@/lib/accountPreferences'
import { expectedSessionUser } from '@/lib/sessionGuard'

export type Theme = 'light' | 'dark' | 'auto'
export const BRAND_COLORS = ['blue', 'violet', 'teal', 'green', 'amber', 'rose'] as const
export type BrandColor = (typeof BRAND_COLORS)[number]
export const MOTION_LEVELS = ['minimal', 'balanced', 'expressive'] as const
export type MotionLevel = (typeof MOTION_LEVELS)[number]

export const THEME_STORAGE_KEY = 'meridian.theme'
export const BRAND_COLOR_STORAGE_KEY = 'meridian.brandColor'
export const MOTION_LEVEL_STORAGE_KEY = 'meridian.motionLevel'
export const SIDEBAR_STORAGE_KEY = 'meridian.sidebarCollapsed'
export const CALENDAR_TASKS_STORAGE_KEY = 'meridian.calendarShowTasks'
export const CALENDAR_TIME_RECORDS_STORAGE_KEY = 'meridian.calendarShowTimeRecords'
export const CALENDAR_SNAP_MINUTES_STORAGE_KEY = 'meridian.calendarSnapMinutes'
export const CALENDAR_SNAP_MINUTES_DEFAULT = 5
export const CALENDAR_SNAP_MINUTES_MIN = 1
export const CALENDAR_SNAP_MINUTES_MAX = 30
export const TAG_DISPLAY_PREFS_STORAGE_KEY = 'meridian.tagDisplayPrefs'

type TagDisplayPreference = {
  count: number
  unlimited: boolean
}

type TagDisplayPreferences = {
  calendar: TagDisplayPreference
  list: TagDisplayPreference
}

const DEFAULT_TAG_DISPLAY_PREFERENCE: TagDisplayPreference = { count: 2, unlimited: false }

function readTagDisplayPreference(value: unknown): TagDisplayPreference {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return { ...DEFAULT_TAG_DISPLAY_PREFERENCE }
  }
  const preference = value as Record<string, unknown>
  const count = preference.count
  return {
    count:
      typeof count === 'number' && Number.isSafeInteger(count) && count > 0
        ? count
        : DEFAULT_TAG_DISPLAY_PREFERENCE.count,
    unlimited: preference.unlimited === true,
  }
}

function readTagDisplayPreferences(): TagDisplayPreferences {
  const stored = localStorage.getItem(accountPreferenceKey(TAG_DISPLAY_PREFS_STORAGE_KEY))
  if (stored === null) {
    return {
      calendar: { ...DEFAULT_TAG_DISPLAY_PREFERENCE },
      list: { ...DEFAULT_TAG_DISPLAY_PREFERENCE },
    }
  }
  try {
    const parsed: unknown = JSON.parse(stored)
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      throw new TypeError('标签显示偏好必须是对象。')
    }
    const preferences = parsed as Record<string, unknown>
    return {
      calendar: readTagDisplayPreference(preferences.calendar),
      list: readTagDisplayPreference(preferences.list),
    }
  } catch {
    return {
      calendar: { ...DEFAULT_TAG_DISPLAY_PREFERENCE },
      list: { ...DEFAULT_TAG_DISPLAY_PREFERENCE },
    }
  }
}

function readStoredTheme(): Theme {
  const stored = localStorage.getItem(THEME_STORAGE_KEY)
  if (stored === 'light' || stored === 'dark' || stored === 'auto') return stored
  return 'auto'
}

function readStoredBrandColor(): BrandColor {
  const stored = localStorage.getItem(BRAND_COLOR_STORAGE_KEY)
  return BRAND_COLORS.find((color) => color === stored) ?? 'blue'
}

function readStoredMotionLevel(): MotionLevel {
  const stored = localStorage.getItem(MOTION_LEVEL_STORAGE_KEY)
  return MOTION_LEVELS.find((level) => level === stored) ?? 'balanced'
}

function readSidebarCollapsed(): boolean {
  return localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true'
}

function readCalendarShowTasks(): boolean {
  return localStorage.getItem(accountPreferenceKey(CALENDAR_TASKS_STORAGE_KEY)) !== 'false'
}

function readCalendarShowTimeRecords(): boolean {
  return localStorage.getItem(accountPreferenceKey(CALENDAR_TIME_RECORDS_STORAGE_KEY)) !== 'false'
}

function readCalendarSnapMinutes(): number {
  const stored = Number(
    localStorage.getItem(accountPreferenceKey(CALENDAR_SNAP_MINUTES_STORAGE_KEY)),
  )
  if (
    Number.isInteger(stored) &&
    stored >= CALENDAR_SNAP_MINUTES_MIN &&
    stored <= CALENDAR_SNAP_MINUTES_MAX
  ) {
    return stored
  }
  return CALENDAR_SNAP_MINUTES_DEFAULT
}

/**
 * UI 偏好。只持久化界面设置 —— 业务数据一律不缓存到 localStorage，
 * 否则会和服务端的 ETag / 版本语义打架。
 */
export const useUiStore = defineStore('ui', () => {
  const theme = ref<Theme>(readStoredTheme())
  const brandColor = ref<BrandColor>(readStoredBrandColor())
  const motionLevel = ref<MotionLevel>(readStoredMotionLevel())
  const reducedMotion = usePreferredReducedMotion()
  // 系统偏好只覆盖实际效果，设置页仍显示用户存储的档位。
  const effectiveMotionLevel = computed(() =>
    reducedMotion.value === 'reduce' ? 'minimal' : motionLevel.value,
  )
  watch(effectiveMotionLevel, applyMotionLevel, { flush: 'sync' })
  /** 桌面侧栏是否收成 56px 图标栏。手机 Sheet 开合不走这里。 */
  const sidebarCollapsed = ref(readSidebarCollapsed())
  const calendarShowTasks = useAccountPreference(readCalendarShowTasks)
  const calendarShowTimeRecords = useAccountPreference(readCalendarShowTimeRecords)
  const calendarSnapMinutes = useAccountPreference(readCalendarSnapMinutes)
  const tagDisplayPreferences = useAccountPreference(readTagDisplayPreferences)
  const calendarTagCount = computed(() => tagDisplayPreferences.value.calendar.count)
  const calendarTagsUnlimited = computed(() => tagDisplayPreferences.value.calendar.unlimited)
  const calendarTagLimit = computed<number | null>(() =>
    calendarTagsUnlimited.value ? null : calendarTagCount.value,
  )
  const listTagCount = computed(() => tagDisplayPreferences.value.list.count)
  const listTagsUnlimited = computed(() => tagDisplayPreferences.value.list.unlimited)
  const listTagLimit = computed<number | null>(() =>
    listTagsUnlimited.value ? null : listTagCount.value,
  )
  const commandPaletteOpen = ref(false)
  const commandQuery = ref('')
  const quickOpen = ref(false)
  const createMenuOpen = ref(false)
  /** 表单「更多选项」在当前会话内记住，不写 localStorage（docs/11 10.1）。 */
  const expandedFormSections = ref<Record<string, boolean>>({})

  watch(
    expectedSessionUser,
    () => {
      closeCommandPalette()
      createMenuOpen.value = false
      quickOpen.value = false
      expandedFormSections.value = {}
    },
    { flush: 'sync' },
  )

  let mediaQuery: MediaQueryList | undefined
  let mediaHandler: (() => void) | undefined

  function applyTheme(): void {
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
    const dark = theme.value === 'dark' || (theme.value === 'auto' && prefersDark)
    document.documentElement.classList.toggle('dark', dark)
    document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
  }

  function applyBrandColor(): void {
    document.documentElement.dataset.brandColor = brandColor.value
  }

  function applyMotionLevel(): void {
    document.documentElement.dataset.motionLevel = effectiveMotionLevel.value
  }

  function stopMediaListener(): void {
    if (mediaQuery && mediaHandler) {
      mediaQuery.removeEventListener('change', mediaHandler)
    }
    mediaQuery = undefined
    mediaHandler = undefined
  }

  function syncMediaListener(): void {
    stopMediaListener()
    if (theme.value !== 'auto') return
    mediaQuery = window.matchMedia('(prefers-color-scheme: dark)')
    mediaHandler = () => applyTheme()
    mediaQuery.addEventListener('change', mediaHandler)
  }

  function startThemeSync(): void {
    applyTheme()
    applyBrandColor()
    applyMotionLevel()
    syncMediaListener()
  }

  function stopThemeSync(): void {
    stopMediaListener()
  }

  function applyThemeChoice(next: Theme): void {
    theme.value = next
    applyTheme()
    syncMediaListener()
  }

  function setTheme(next: Theme): void {
    applyThemeChoice(next)
    localStorage.setItem(THEME_STORAGE_KEY, next)
  }

  /** 设置主题强调色并保存在本机。 */
  function setBrandColor(next: BrandColor): void {
    if (!BRAND_COLORS.includes(next)) throw new TypeError('不支持的主题色。')
    brandColor.value = next
    applyBrandColor()
    localStorage.setItem(BRAND_COLOR_STORAGE_KEY, next)
  }

  /** 设置界面动画程度并保存在本机。 */
  function setMotionLevel(next: MotionLevel): void {
    if (!MOTION_LEVELS.includes(next)) throw new TypeError('不支持的动画程度。')
    motionLevel.value = next
    localStorage.setItem(MOTION_LEVEL_STORAGE_KEY, next)
  }

  /** 预览主题：改 DOM，不写 localStorage（给 /widget `?theme=` 用）。 */
  function previewTheme(next: Theme): void {
    applyThemeChoice(next)
  }

  function cycleTheme(): void {
    const order: Theme[] = ['auto', 'light', 'dark']
    const index = order.indexOf(theme.value)
    const next = order[(index + 1) % order.length]
    if (next) setTheme(next)
  }

  function setSidebarCollapsed(collapsed: boolean): void {
    sidebarCollapsed.value = collapsed
    localStorage.setItem(SIDEBAR_STORAGE_KEY, String(collapsed))
  }

  function toggleSidebarCollapsed(): void {
    setSidebarCollapsed(!sidebarCollapsed.value)
  }

  function setCalendarShowTasks(show: boolean): void {
    calendarShowTasks.value = show
    localStorage.setItem(accountPreferenceKey(CALENDAR_TASKS_STORAGE_KEY), String(show))
  }

  function setCalendarShowTimeRecords(show: boolean): void {
    calendarShowTimeRecords.value = show
    localStorage.setItem(accountPreferenceKey(CALENDAR_TIME_RECORDS_STORAGE_KEY), String(show))
  }

  /** 设置日历拖动的吸附步进并保存在本机。 */
  function setCalendarSnapMinutes(minutes: number): void {
    if (
      !Number.isInteger(minutes) ||
      minutes < CALENDAR_SNAP_MINUTES_MIN ||
      minutes > CALENDAR_SNAP_MINUTES_MAX
    ) {
      throw new RangeError('日历拖动步进必须是 1 到 30 之间的整数分钟')
    }
    calendarSnapMinutes.value = minutes
    localStorage.setItem(accountPreferenceKey(CALENDAR_SNAP_MINUTES_STORAGE_KEY), String(minutes))
  }

  function persistTagDisplayPreferences(): void {
    localStorage.setItem(
      accountPreferenceKey(TAG_DISPLAY_PREFS_STORAGE_KEY),
      JSON.stringify(tagDisplayPreferences.value),
    )
  }

  function setTagCount(view: keyof TagDisplayPreferences, count: number): void {
    if (!Number.isSafeInteger(count) || count < 1) {
      throw new RangeError('标签显示数量必须是大于等于 1 的整数。')
    }
    tagDisplayPreferences.value = {
      ...tagDisplayPreferences.value,
      [view]: { ...tagDisplayPreferences.value[view], count },
    }
    persistTagDisplayPreferences()
  }

  function setTagUnlimited(view: keyof TagDisplayPreferences, unlimited: boolean): void {
    tagDisplayPreferences.value = {
      ...tagDisplayPreferences.value,
      [view]: { ...tagDisplayPreferences.value[view], unlimited },
    }
    persistTagDisplayPreferences()
  }

  /** 设置日历视图的标签数量上限。 */
  function setCalendarTagCount(count: number): void {
    setTagCount('calendar', count)
  }

  /** 设置日历视图是否显示全部标签。 */
  function setCalendarTagsUnlimited(unlimited: boolean): void {
    setTagUnlimited('calendar', unlimited)
  }

  /** 设置列表视图的标签数量上限。 */
  function setListTagCount(count: number): void {
    setTagCount('list', count)
  }

  /** 设置列表视图是否显示全部标签。 */
  function setListTagsUnlimited(unlimited: boolean): void {
    setTagUnlimited('list', unlimited)
  }

  function openCommandPalette(query?: string): void {
    if (query != null) commandQuery.value = query
    commandPaletteOpen.value = true
  }

  function closeCommandPalette(): void {
    commandPaletteOpen.value = false
    commandQuery.value = ''
  }

  function toggleCommandPalette(): void {
    commandPaletteOpen.value = !commandPaletteOpen.value
  }

  function setFormSectionExpanded(id: string, expanded: boolean): void {
    expandedFormSections.value = { ...expandedFormSections.value, [id]: expanded }
  }

  onScopeDispose(() => {
    stopThemeSync()
  })

  return {
    theme,
    brandColor,
    motionLevel,
    effectiveMotionLevel,
    sidebarCollapsed,
    calendarShowTasks,
    calendarShowTimeRecords,
    calendarSnapMinutes,
    calendarTagCount,
    calendarTagsUnlimited,
    calendarTagLimit,
    listTagCount,
    listTagsUnlimited,
    listTagLimit,
    commandPaletteOpen,
    commandQuery,
    quickOpen,
    createMenuOpen,
    expandedFormSections,
    applyTheme,
    setTheme,
    setBrandColor,
    setMotionLevel,
    previewTheme,
    cycleTheme,
    startThemeSync,
    stopThemeSync,
    setSidebarCollapsed,
    toggleSidebarCollapsed,
    setCalendarShowTasks,
    setCalendarShowTimeRecords,
    setCalendarSnapMinutes,
    setCalendarTagCount,
    setCalendarTagsUnlimited,
    setListTagCount,
    setListTagsUnlimited,
    openCommandPalette,
    closeCommandPalette,
    toggleCommandPalette,
    setFormSectionExpanded,
  }
})
