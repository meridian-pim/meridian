import { reactive } from 'vue'

import {
  activeOfflineUser,
  clearOfflineIdentity,
  clearOfflineSnapshot,
  offlineGeneration,
  readOfflineSnapshot,
  type OfflineSnapshot,
} from '@/lib/offlineStore'
import type { SyncSettings } from '@/api/types'

/** 当前标签页使用的离线快照状态；不会持久化额外的会话凭据。 */
export const offlineState = reactive({
  snapshot: null as OfflineSnapshot | null,
  displayingStale: false,
  preferCache: false,
  fallbackCount: 0,
})

/** 只载入与当前在线认证用户一致的离线数据。 */
export async function loadOfflineSnapshot(
  userId: number,
  expectedSettings?: SyncSettings | null,
): Promise<OfflineSnapshot | null> {
  if (activeOfflineUser() !== userId) return null
  const generation = offlineGeneration()
  const snapshot = await readOfflineSnapshot(userId)
  if (activeOfflineUser() !== userId || generation !== offlineGeneration()) return null
  if (
    snapshot &&
    expectedSettings !== undefined &&
    (!expectedSettings?.data_cache ||
      !expectedSettings.page_cache ||
      (snapshot.user.sync_settings?.contact_details && !expectedSettings.contact_details))
  ) {
    await clearOfflineSnapshot(userId)
    offlineState.snapshot = null
    offlineState.displayingStale = false
    offlineState.preferCache = false
    return null
  }
  if (
    snapshot?.user.id !== userId ||
    !snapshot.user.sync_settings?.data_cache ||
    !snapshot.user.sync_settings.page_cache
  ) {
    offlineState.snapshot = null
    offlineState.displayingStale = false
    offlineState.preferCache = false
    return null
  }
  offlineState.snapshot = snapshot
  offlineState.preferCache = true
  offlineState.displayingStale = true
  return snapshot
}

/** 使用缓存回答请求时标明当前页面显示旧数据。 */
export function markOfflineDataUsed(): void {
  offlineState.displayingStale = true
  offlineState.fallbackCount += 1
}

/** 成功完成在线同步后清除旧数据提示。 */
export function markOfflineDataFresh(): void {
  offlineState.displayingStale = false
}

/** 退出账号时清除内存身份，避免在同一页面泄露上一用户的数据。 */
export function resetOfflineState(): void {
  clearOfflineIdentity()
  offlineState.snapshot = null
  offlineState.displayingStale = false
  offlineState.preferCache = false
}
