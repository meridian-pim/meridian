import { api, isNetworkError } from '@/api/client'
import type { components } from '@/api/generated/schema'
import type { AuthSession } from '@/api/types'
import { activeOfflineUser, readOfflineSnapshot } from '@/lib/offlineStore'

export type SetupDefaults = components['schemas']['SetupDefaultsOut']
export type SetupStatus = components['schemas']['SetupStatusOut']
export type SetupIn = components['schemas']['SetupIn']

let cachedNeedsSetup: boolean | undefined

export function invalidateSetupStatus(): void {
  cachedNeedsSetup = undefined
}

export function markSetupComplete(): void {
  cachedNeedsSetup = false
}

/** 业务错误不当成「需要向导」；断网向上抛给路由显示提示。所有失败都不缓存。 */
export async function getNeedsSetup(): Promise<boolean> {
  if (cachedNeedsSetup !== undefined) return cachedNeedsSetup
  try {
    const status = await api.get<SetupStatus>('/setup', { skipUnauthorizedHandler: true })
    cachedNeedsSetup = status.needs_setup
    return cachedNeedsSetup
  } catch (error) {
    if (isNetworkError(error)) {
      const userId = activeOfflineUser()
      const snapshot = userId == null ? null : await readOfflineSnapshot(userId)
      if (snapshot?.user.id === userId && snapshot.user.sync_settings?.data_cache) return false
      throw error
    }
    return false
  }
}

export async function fetchSetupStatus(): Promise<SetupStatus> {
  return api.get<SetupStatus>('/setup', { skipUnauthorizedHandler: true })
}

export async function completeSetup(body: SetupIn): Promise<AuthSession> {
  const session = await api.post<AuthSession>('/setup', body, { skipUnauthorizedHandler: true })
  markSetupComplete()
  return session
}
