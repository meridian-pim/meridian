import { defineStore } from 'pinia'
import { ref } from 'vue'

export type Theme = 'light' | 'dark' | 'auto'

const STORAGE_KEY = 'meridian.theme'

/**
 * UI 偏好。只持久化界面设置 —— 业务数据一律不缓存到 localStorage，
 * 否则会和服务端的 ETag / 版本语义打架。
 */
export const useUiStore = defineStore('ui', () => {
  const theme = ref<Theme>((localStorage.getItem(STORAGE_KEY) as Theme | null) ?? 'auto')
  const sidebarOpen = ref(true)

  function applyTheme(): void {
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
    const dark = theme.value === 'dark' || (theme.value === 'auto' && prefersDark)
    document.documentElement.classList.toggle('dark', dark)
  }

  function setTheme(next: Theme): void {
    theme.value = next
    localStorage.setItem(STORAGE_KEY, next)
    applyTheme()
  }

  function toggleSidebar(): void {
    sidebarOpen.value = !sidebarOpen.value
  }

  return { theme, sidebarOpen, applyTheme, setTheme, toggleSidebar }
})
