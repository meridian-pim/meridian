import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, ApiError, clearCsrfToken } from '@/api/client'
import type { AuthSession, CurrentUser } from '@/api/types'

/**
 * 登录身份。不持久化到 localStorage —— 会话在 HttpOnly cookie 里，
 * 业务数据走 vue-query。
 */
export const useAuthStore = defineStore('auth', () => {
  const user = ref<CurrentUser | null>(null)
  const hydrated = ref(false)
  let hydrateInflight: Promise<void> | null = null

  const isAuthenticated = computed(() => user.value !== null)
  const isAdmin = computed(() => user.value?.is_admin === true)

  function applySession(session: AuthSession): void {
    user.value = session.user
    hydrated.value = true
  }

  function clear(): void {
    user.value = null
    clearCsrfToken()
  }

  /** 管理接口 403 后降级 is_admin，避免守卫反复放行 /admin。 */
  function markNotAdmin(): void {
    if (user.value?.is_admin) {
      user.value = { ...user.value, is_admin: false }
    }
  }

  async function login(username: string, password: string): Promise<CurrentUser> {
    const session = await api.post<AuthSession>(
      '/auth/login',
      { username, password },
      { skipUnauthorizedHandler: true },
    )
    applySession(session)
    return session.user
  }

  async function logout(): Promise<void> {
    try {
      await api.post('/auth/logout')
    } finally {
      clear()
      hydrated.value = true
    }
  }

  async function fetchMe(): Promise<CurrentUser | null> {
    try {
      const session = await api.get<AuthSession>('/auth/me', { skipUnauthorizedHandler: true })
      applySession(session)
      return session.user
    } catch (error) {
      if (error instanceof ApiError && error.isUnauthorized) {
        user.value = null
        hydrated.value = true
        return null
      }
      throw error
    }
  }

  /** 首次导航时调一次 /auth/me。401 视为未登录；其它错误不把 hydrated 钉死，以便重试。 */
  async function hydrate(): Promise<void> {
    if (hydrated.value) return
    if (!hydrateInflight) {
      hydrateInflight = fetchMe()
        .then(() => undefined)
        .catch(() => {
          user.value = null
        })
        .finally(() => {
          hydrateInflight = null
        })
    }
    await hydrateInflight
  }

  return {
    user,
    hydrated,
    isAuthenticated,
    isAdmin,
    login,
    logout,
    fetchMe,
    hydrate,
    applySession,
    clear,
    markNotAdmin,
  }
})
