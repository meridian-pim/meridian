import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'
import type { AuthSession } from '@/api/types'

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

/** 探测失败不当成「需要向导」，避免把已有实例锁在 /setup。错误不缓存，以便重试。 */
export async function getNeedsSetup(): Promise<boolean> {
  if (cachedNeedsSetup !== undefined) return cachedNeedsSetup
  try {
    const status = await api.get<SetupStatus>('/setup', { skipUnauthorizedHandler: true })
    cachedNeedsSetup = status.needs_setup
    return cachedNeedsSetup
  } catch {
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
