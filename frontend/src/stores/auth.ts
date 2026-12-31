import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, ApiError, clearCsrfToken, isNetworkError } from '@/api/client'
import type { AuthSession, CurrentUser } from '@/api/types'
import { lockWrites, readOnly, startupFailure } from '@/lib/offlineAccess'
import { loadOfflineSnapshot, resetOfflineState } from '@/lib/offlineState'
import { activeOfflineUser, announceSessionChange } from '@/lib/offlineStore'
import { queryClient } from '@/lib/query'
import { bindSessionRevision, clearSessionRevision, sessionRevision } from '@/lib/sessionGuard'

/**
 * 登录身份。不持久化到 localStorage —— 会话在 HttpOnly cookie 里，
 * 业务数据走 vue-query。
 */
export const useAuthStore = defineStore('auth', () => {
  const signedOutKey = 'meridian.session.local-signout'
  const user = ref<CurrentUser | null>(null)
  const hydrated = ref(false)
  const offlineSession = ref(false)
  let hydrateInflight: Promise<void> | null = null
  let identityVersion = 0

  const isAuthenticated = computed(() => user.value !== null)
  const isAdmin = computed(() => user.value?.is_admin === true)

  function applySession(session: AuthSession): void {
    if (user.value && user.value.id !== session.user.id) {
      resetOfflineState()
      queryClient.clear()
    }
    identityVersion += 1
    user.value = session.user
    bindSessionRevision(session.user.id)
    offlineSession.value = false
    hydrated.value = true
  }

  async function restoreLocal(): Promise<boolean> {
    if (localStorage.getItem(signedOutKey)) return false
    if (hydrated.value) return offlineSession.value
    const revision = sessionRevision()
    const version = identityVersion
    const id = activeOfflineUser()
    if (id == null) return false
    try {
      const snapshot = await loadOfflineSnapshot(id)
      if (!snapshot || revision !== sessionRevision() || version !== identityVersion) return false
      identityVersion += 1
      bindSessionRevision(id)
      lockWrites()
      user.value = { ...snapshot.user, is_admin: false }
      offlineSession.value = true
      hydrated.value = true
      return true
    } catch {
      startupFailure.value = 'storage'
      return false
    }
  }

  function clear(): void {
    lockWrites()
    identityVersion += 1
    clearSessionRevision()
    user.value = null
    offlineSession.value = false
    resetOfflineState()
    queryClient.clear()
    clearCsrfToken()
  }

  /** 管理接口 403 后降级 is_admin，避免守卫反复放行 /admin。 */
  function markNotAdmin(): void {
    if (user.value?.is_admin) {
      user.value = { ...user.value, is_admin: false }
    }
  }

  /** 会话 cookie 已更换时清除旧查询，并通知其他标签页核对账号。 */
  function establishSession(session: AuthSession): void {
    queryClient.clear()
    resetOfflineState()
    applySession(session)
    readOnly.value = false
    localStorage.removeItem(signedOutKey)
    announceSessionChange(session.user.id)
    bindSessionRevision(session.user.id)
  }

  /** 登录或初始化响应后核验共享 cookie，避免并发登录造成身份错配。 */
  async function confirmAndEstablishSession(session: AuthSession): Promise<CurrentUser> {
    const revision = sessionRevision()
    const version = identityVersion
    const confirmed = await api.get<AuthSession>('/auth/me', {
      skipUnauthorizedHandler: true,
      networkOnly: true,
    })
    if (
      revision !== sessionRevision() ||
      version !== identityVersion ||
      confirmed.user.id !== session.user.id
    ) {
      throw new Error('会话已变化，请重新登录')
    }
    establishSession(confirmed)
    return confirmed.user
  }

  async function login(username: string, password: string): Promise<CurrentUser> {
    const session = await api.post<AuthSession>(
      '/auth/login',
      { username, password },
      { skipUnauthorizedHandler: true },
    )
    return await confirmAndEstablishSession(session)
  }

  async function logout(): Promise<void> {
    try {
      await api.post('/auth/logout')
    } catch (error) {
      // 即使服务端未收到退出请求，本机也必须重新登录。
      localStorage.setItem(signedOutKey, '1')
      if (!isNetworkError(error)) throw error
    } finally {
      clear()
      announceSessionChange(null)
      hydrated.value = true
    }
  }

  async function fetchMe(requireAdmin = false): Promise<CurrentUser | null> {
    const revision = sessionRevision()
    const version = identityVersion
    const expectedUser = user.value?.id
    let appliedVersion: number | null = null
    try {
      const session = await api.get<AuthSession>('/auth/me', {
        skipUnauthorizedHandler: true,
        expectedUser,
      })
      if (revision !== sessionRevision() || version !== identityVersion)
        throw new Error('会话已变化，请重试')
      if (expectedUser != null && session.user.id !== expectedUser) {
        clear()
        hydrated.value = true
        return null
      }
      if (activeOfflineUser() != null && activeOfflineUser() !== session.user.id)
        resetOfflineState()
      applySession(session)
      appliedVersion = identityVersion
      if (activeOfflineUser() === session.user.id) {
        const snapshot = await loadOfflineSnapshot(
          session.user.id,
          session.user.sync_settings ?? null,
        )
        if (!snapshot) await queryClient.resetQueries()
      } else if (!session.user.sync_settings?.data_cache) resetOfflineState()
      if (revision !== sessionRevision() || appliedVersion !== identityVersion)
        throw new Error('会话已变化，请重试')
      readOnly.value = requireAdmin && !session.user.is_admin
      return session.user
    } catch (error) {
      if (revision !== sessionRevision() || (appliedVersion ?? version) !== identityVersion)
        throw error
      if (error instanceof ApiError && (error.isUnauthorized || error.isForbidden)) {
        clear()
        hydrated.value = true
        return null
      }
      throw error
    }
  }

  /** 首次导航时调一次 /auth/me。401 视为未登录；其它错误不把 hydrated 钉死，以便重试。 */
  async function hydrate(): Promise<void> {
    if (hydrated.value || localStorage.getItem(signedOutKey)) return
    if (!hydrateInflight) {
      const revision = sessionRevision()
      const version = identityVersion
      hydrateInflight = fetchMe()
        .then(() => undefined)
        .catch(async (error: unknown) => {
          if (revision !== sessionRevision() || version !== identityVersion) return
          if (isNetworkError(error) && (await restoreLocal())) return
          startupFailure.value ??= 'session'
          if (revision === sessionRevision() && version === identityVersion) user.value = null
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
    offlineSession,
    isAuthenticated,
    isAdmin,
    login,
    logout,
    fetchMe,
    restoreLocal,
    hydrate,
    applySession,
    establishSession,
    confirmAndEstablishSession,
    clear,
    markNotAdmin,
  }
})
