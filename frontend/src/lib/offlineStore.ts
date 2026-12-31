import type { Directories } from '@/lib/offlineResources'
import type { ContactListItemOut, ContactOut } from '@/api/contacts'
import type { EventOccurrenceOut, EventOut } from '@/api/events'
import type { HighlightOccurrenceOut } from '@/api/highlights'
import type { TaskOccurrenceOut, TaskOut } from '@/api/tasks'
import type { TimeRecordOut } from '@/api/time'
import type { CurrentUser } from '@/api/types'
import { SESSION_CHANGED_KEY } from '@/lib/sessionGuard'

/** 一次完整下载的用户数据，写入 IndexedDB 时整体替换，避免混合不同下载批次。 */
export interface OfflineSnapshot extends Directories {
  user: CurrentUser
  savedAt: number
  eventWindow: { start: string; end: string }
  taskWindow: { start: string; end: string }
  timeWindow: { start: string; end: string }
  events: EventOccurrenceOut[]
  tasks: TaskOccurrenceOut[]
  contacts: ContactListItemOut[]
  eventDetails: Record<string, EventOut>
  taskDetails: Record<string, TaskOut>
  contactDetails: Record<string, ContactOut>
  highlights: HighlightOccurrenceOut[]
  timeRecords: TimeRecordOut[]
}

const DATABASE = 'meridian-offline'
const STORE = 'snapshots'
export const ACTIVE_USER_KEY = 'meridian.offline.active-user'
const REVISION_KEY = 'meridian.offline.revision'
let generation = 0
const pendingWrites = new Set<IDBTransaction>()

/** 为一次下载捕获账号状态，防止注销或清理后旧请求重新写入。 */
export function offlineGeneration(): string {
  return `${generation}:${localStorage.getItem(REVISION_KEY) ?? ''}`
}

function cancelPendingWrites(): void {
  generation += 1
  for (const transaction of pendingWrites) {
    try {
      transaction.abort()
    } catch (error) {
      if (!(error instanceof DOMException && error.name === 'InvalidStateError')) throw error
    }
  }
}

window.addEventListener('storage', (event) => {
  if (event.key === REVISION_KEY) cancelPendingWrites()
})

function openDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1)
    request.onupgradeneeded = () => request.result.createObjectStore(STORE)
    request.onerror = () => reject(request.error)
    request.onblocked = () => reject(new Error('离线数据库升级被其他页面阻止'))
    request.onsuccess = () => resolve(request.result)
  })
}

/** 通知其他标签页共享 cookie 的账号已经变化。 */
export function announceSessionChange(userId: number | null): void {
  localStorage.setItem(
    SESSION_CHANGED_KEY,
    JSON.stringify({ userId, nonce: `${Date.now()}-${Math.random()}` }),
  )
}

/** 读取本机上一次在线认证并启用数据缓存的用户编号。 */
export function activeOfflineUser(): number | null {
  const raw = localStorage.getItem(ACTIVE_USER_KEY)
  if (!raw || !/^[1-9]\d*$/.test(raw)) return null
  const id = Number(raw)
  if (!Number.isSafeInteger(id)) return null
  const revision = localStorage.getItem(SESSION_CHANGED_KEY)
  if (revision) {
    try {
      if (JSON.parse(revision)?.userId !== id) return null
    } catch {
      return null
    }
  }
  return id
}

/** 注销或切换账号时撤销离线入口；不删除用户主动保存的数据。 */
export function clearOfflineIdentity(): void {
  cancelPendingWrites()
  localStorage.setItem(REVISION_KEY, `${Date.now()}-${Math.random()}`)
  localStorage.removeItem(ACTIVE_USER_KEY)
}

/** 读取指定用户的完整快照。 */
export async function readOfflineSnapshot(userId: number): Promise<OfflineSnapshot | null> {
  const db = await openDatabase()
  try {
    return await new Promise((resolve, reject) => {
      const request = db.transaction(STORE, 'readonly').objectStore(STORE).get(userId)
      request.onsuccess = () => resolve((request.result as OfflineSnapshot | undefined) ?? null)
      request.onerror = () => reject(request.error)
    })
  } finally {
    db.close()
  }
}

/** 原子替换当前用户的快照，成功后才启用离线入口。 */
export async function writeOfflineSnapshot(
  snapshot: OfflineSnapshot,
  expectedGeneration: string,
): Promise<void> {
  if (offlineGeneration() !== expectedGeneration) throw new Error('离线下载已取消')
  const db = await openDatabase()
  try {
    await new Promise<void>((resolve, reject) => {
      if (offlineGeneration() !== expectedGeneration) {
        reject(new Error('离线下载已取消'))
        return
      }
      const transaction = db.transaction(STORE, 'readwrite')
      pendingWrites.add(transaction)
      transaction.objectStore(STORE).put(snapshot, snapshot.user.id)
      transaction.oncomplete = () => {
        pendingWrites.delete(transaction)
        resolve()
      }
      transaction.onerror = () => {
        pendingWrites.delete(transaction)
        reject(transaction.error)
      }
      transaction.onabort = () => {
        pendingWrites.delete(transaction)
        reject(transaction.error ?? new Error('保存离线数据已取消'))
      }
    })
    if (offlineGeneration() !== expectedGeneration) throw new Error('离线下载已取消')
    localStorage.setItem(ACTIVE_USER_KEY, String(snapshot.user.id))
  } finally {
    db.close()
  }
}

/** 清除指定用户的离线数据和离线入口。 */
export async function clearOfflineSnapshot(userId: number): Promise<void> {
  clearOfflineIdentity()
  const db = await openDatabase()
  try {
    await new Promise<void>((resolve, reject) => {
      const transaction = db.transaction(STORE, 'readwrite')
      transaction.objectStore(STORE).delete(userId)
      transaction.oncomplete = () => resolve()
      transaction.onerror = () => reject(transaction.error)
      transaction.onabort = () => reject(transaction.error ?? new Error('清除离线数据已取消'))
    })
  } finally {
    db.close()
  }
}

/** 清除这台设备保存的全部离线用户数据和离线入口。 */
export async function clearOfflineSnapshots(): Promise<void> {
  clearOfflineIdentity()
  const db = await openDatabase()
  try {
    await new Promise<void>((resolve, reject) => {
      const transaction = db.transaction(STORE, 'readwrite')
      transaction.objectStore(STORE).clear()
      transaction.oncomplete = () => resolve()
      transaction.onerror = () => reject(transaction.error)
      transaction.onabort = () => reject(transaction.error ?? new Error('清除离线数据已取消'))
    })
  } finally {
    db.close()
  }
}
