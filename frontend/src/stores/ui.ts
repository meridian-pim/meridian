import { defineStore } from 'pinia'
import { onScopeDispose, ref } from 'vue'

export type Theme = 'light' | 'dark' | 'auto'

export const THEME_STORAGE_KEY = 'meridian.theme'
export const SIDEBAR_STORAGE_KEY = 'meridian.sidebarCollapsed'
export const CALENDAR_TASKS_STORAGE_KEY = 'meridian.calendarShowTasks'
export const CALENDAR_TIME_RECORDS_STORAGE_KEY = 'meridian.calendarShowTimeRecords'

function readStoredTheme(): Theme {
  const stored = localStorage.getItem(THEME_STORAGE_KEY)
  if (stored === 'light' || stored === 'dark' || stored === 'auto') return stored
  return 'auto'
}

function readSidebarCollapsed(): boolean {
  return localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true'
}

function readCalendarShowTasks(): boolean {
  return localStorage.getItem(CALENDAR_TASKS_STORAGE_KEY) === 'true'
}

function readCalendarShowTimeRecords(): boolean {
  return localStorage.getItem(CALENDAR_TIME_RECORDS_STORAGE_KEY) === 'true'
}

/**
 * UI 偏好。只持久化界面设置 —— 业务数据一律不缓存到 localStorage，
 * 否则会和服务端的 ETag / 版本语义打架。
 */
export const useUiStore = defineStore('ui', () => {
  const theme = ref<Theme>(readStoredTheme())
  /** 桌面侧栏是否收成 56px 图标栏。手机 Sheet 开合不走这里。 */
  const sidebarCollapsed = ref(readSidebarCollapsed())
  const calendarShowTasks = ref(readCalendarShowTasks())
  const calendarShowTimeRecords = ref(readCalendarShowTimeRecords())
  const commandPaletteOpen = ref(false)
  const commandQuery = ref('')
  const createMenuOpen = ref(false)
  /** 表单「更多选项」在当前会话内记住，不写 localStorage（docs/11 10.1）。 */
  const expandedFormSections = ref<Record<string, boolean>>({})

  let mediaQuery: MediaQueryList | undefined
  let mediaHandler: (() => void) | undefined

  function applyTheme(): void {
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
    const dark = theme.value === 'dark' || (theme.value === 'auto' && prefersDark)
    document.documentElement.classList.toggle('dark', dark)
    document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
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
    localStorage.setItem(CALENDAR_TASKS_STORAGE_KEY, String(show))
  }

  function setCalendarShowTimeRecords(show: boolean): void {
    calendarShowTimeRecords.value = show
    localStorage.setItem(CALENDAR_TIME_RECORDS_STORAGE_KEY, String(show))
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
    sidebarCollapsed,
    calendarShowTasks,
    calendarShowTimeRecords,
    commandPaletteOpen,
    commandQuery,
    createMenuOpen,
    expandedFormSections,
    applyTheme,
    setTheme,
    previewTheme,
    cycleTheme,
    startThemeSync,
    stopThemeSync,
    setSidebarCollapsed,
    toggleSidebarCollapsed,
    setCalendarShowTasks,
    setCalendarShowTimeRecords,
    openCommandPalette,
    closeCommandPalette,
    toggleCommandPalette,
    setFormSectionExpanded,
  }
})
