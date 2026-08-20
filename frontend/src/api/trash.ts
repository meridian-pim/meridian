import { api, type Page } from '@/api/client'
import type { components, operations } from '@/api/generated/schema'

export type TrashEntryOut = components['schemas']['TrashEntryOut']
export type TrashEntryKind = components['schemas']['TrashEntryKind']
export type ResourceAckOut = components['schemas']['ResourceAckOut']
export type TrashListPage = components['schemas']['PageOut_TrashEntryOut_']
export type TrashListQuery = NonNullable<operations['list_trash_api_v1_trash_get']['parameters']['query']>

export function fetchTrash(query: TrashListQuery = {}, signal?: AbortSignal): Promise<Page<TrashEntryOut>> {
  return api.get<TrashListPage>('/trash', { query, signal }).then((page) => ({
    items: page.items,
    next_cursor: page.next_cursor ?? null,
  }))
}

export function restoreTrashEntry(kind: TrashEntryKind, id: string | number): Promise<ResourceAckOut> {
  return api.post<ResourceAckOut>(`/trash/${kind}/${id}/restore`)
}
