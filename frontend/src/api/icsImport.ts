import { api } from '@/api/client'

export type IcsImportConflict = 'skip' | 'overwrite' | 'duplicate'

export interface IcsImportResult {
  collection_id: number
  created: number
  skipped: number
  overwritten: number
  duplicated: number
  failed: number
  errors: string[]
  truncated: boolean
}

export interface IcsImportTarget {
  collection_id?: number
  create_collection_name?: string
}

export interface IcsSubscriptionOut {
  id: number
  name: string
  /** 后端返回脱敏后的地址，不包含可复用的私有访问令牌。 */
  url: string
  collection_id: number
  sync_interval_seconds: number
  enabled: boolean
  last_sync_at: string | null
  last_success_at: string | null
  last_error: string | null
  consecutive_failures: number
  stopped: boolean
}

export interface IcsSubscriptionListOut {
  items: IcsSubscriptionOut[]
}

export interface IcsSubscriptionCreateBody {
  name: string
  url: string
  collection_id?: number
  create_collection_name?: string
  sync_interval_seconds?: number
  on_conflict: IcsImportConflict
}

export interface IcsSubscriptionPatchBody {
  enabled?: boolean
  sync_interval_seconds?: number
  name?: string
}

export interface IcsSyncQueueOut {
  queue_id: number
  job_name: string
  state: string
}

/** 导入本地 iCalendar 文件到指定日历。 */
export function importIcsFile(
  file: File,
  target: IcsImportTarget,
  onConflict: IcsImportConflict,
): Promise<IcsImportResult> {
  const body = new FormData()
  if (target.collection_id !== undefined) {
    body.set('collection_id', String(target.collection_id))
  }
  if (target.create_collection_name !== undefined) {
    body.set('create_collection_name', target.create_collection_name)
  }
  body.set('on_conflict', onConflict)
  body.set('file', file)
  return api.upload<IcsImportResult>('/import', body)
}

/** 从 iCalendar URL 一次性导入到已有或新建日历。 */
export function importIcsUrl(body: {
  url: string
  collection_id?: number
  create_collection_name?: string
  on_conflict: IcsImportConflict
}): Promise<IcsImportResult> {
  return api.post<IcsImportResult>('/ics-import/import-url', body)
}

/** 读取当前用户的 ICS 周期订阅。 */
export function fetchIcsSubscriptions(signal?: AbortSignal): Promise<IcsSubscriptionListOut> {
  return api.get<IcsSubscriptionListOut>('/ics-import/subscriptions', { signal })
}

/** 新建 ICS 周期订阅。 */
export function createIcsSubscription(
  body: IcsSubscriptionCreateBody,
): Promise<IcsSubscriptionOut> {
  return api.post<IcsSubscriptionOut>('/ics-import/subscriptions', body)
}

/** 更新订阅状态、间隔或名称。 */
export function patchIcsSubscription(
  id: number,
  body: IcsSubscriptionPatchBody,
): Promise<IcsSubscriptionOut> {
  return api.patch<IcsSubscriptionOut>(`/ics-import/subscriptions/${id}`, body)
}

/** 将订阅同步任务加入队列。 */
export function enqueueIcsSubscriptionSync(id: number): Promise<IcsSyncQueueOut> {
  return api.post<IcsSyncQueueOut>(`/ics-import/subscriptions/${id}/sync`)
}

/** 退订并由用户选择删除或保留订阅管理的事件。 */
export function unsubscribeIcsSubscription(id: number, deleteEvents: boolean): Promise<void> {
  return api.post<void>(`/ics-import/subscriptions/${id}/unsubscribe`, {
    delete_events: deleteEvents,
  })
}
