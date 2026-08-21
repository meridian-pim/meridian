import { defineStore } from 'pinia'
import { ref } from 'vue'

import { setWidgetBearer } from '@/api/client'

function nonEmpty(value: string | null): string | null {
  return value && value.length > 0 ? value : null
}

function tokenFromSearch(search: string): string | null {
  const raw = search.startsWith('?') ? search.slice(1) : search
  return nonEmpty(new URLSearchParams(raw).get('token'))
}

/** `#token=` 或 `#...?token=`；`#token=wdg_…&theme=dark` 也认。 */
function tokenFromHash(hash: string): string | null {
  if (!hash) return null
  const raw = hash.startsWith('#') ? hash.slice(1) : hash
  if (!raw) return null
  const queryIndex = raw.indexOf('?')
  if (queryIndex >= 0) return tokenFromSearch(raw.slice(queryIndex + 1))
  return tokenFromSearch(raw)
}

function stripQueryToken(): void {
  const url = new URL(window.location.href)
  if (!url.searchParams.has('token')) return
  url.searchParams.delete('token')
  window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`)
}

/**
 * Widget 令牌只在内存里。不要写 localStorage / Pinia persist。
 * `writable` 之后由 GET /widget/today 填，默认 false（token 嵌入只读）。
 */
export const useWidgetAuthStore = defineStore('widgetAuth', () => {
  const writable = ref(false)

  function ingestFromLocation(): void {
    const token = tokenFromHash(window.location.hash) ?? tokenFromSearch(window.location.search)
    if (token) setWidgetBearer(token)
    stripQueryToken()
  }

  return {
    writable,
    ingestFromLocation,
  }
})
