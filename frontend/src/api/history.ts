import { api } from '@/api/client'
import type { Page } from '@/api/client'

export type HistoryKind = 'event' | 'task' | 'contact'

export interface HistoryVersion {
  version: number
  change_type: string
  source: string | null
  actor_type: string | null
  actor_id: number | null
  client_info: string | null
  etag: string | null
  restored_from: number | null
  created_at: string | null
  raw_data: string | null
}

export interface HistoryDiffHunk {
  path: string
  old: string | null
  new: string | null
}

export interface HistoryVersionDetail extends HistoryVersion {
  parsed?: Record<string, unknown> | null
  diff: HistoryDiffHunk[]
}

export interface HistoryRestoreResult {
  id: number
  href: string
  etag: string
  uid: string | null
}

export function fetchHistory(
  kind: HistoryKind,
  id: string | number,
  signal?: AbortSignal,
): Promise<Page<HistoryVersion>> {
  return api.get<Page<HistoryVersion>>(`/history/${kind}/${id}`, { signal })
}

export function fetchHistoryVersion(
  kind: HistoryKind,
  id: string | number,
  version: number,
  signal?: AbortSignal,
): Promise<HistoryVersionDetail> {
  return api.get<HistoryVersionDetail>(`/history/${kind}/${id}/${version}`, { signal })
}

export function restoreHistoryVersion(
  kind: HistoryKind,
  id: string | number,
  version: number,
): Promise<HistoryRestoreResult> {
  return api.post<HistoryRestoreResult>(`/history/${kind}/${id}/${version}/restore`)
}
