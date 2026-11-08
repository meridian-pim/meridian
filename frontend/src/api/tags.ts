import { api } from '@/api/client'
import type { Page } from '@/api/client'

export interface TagCounts {
  event: number
  task: number
  contact: number
}

export interface Tag {
  name: string
  display_name: string
  color: string | null
  counts: TagCounts
}

export function fetchTags(signal?: AbortSignal, networkOnly = false): Promise<Page<Tag>> {
  return api.get<Page<Tag>>('/tags', { signal, networkOnly })
}

export function reorderTags(names: readonly string[], signal?: AbortSignal): Promise<void> {
  return api.put<void>('/tags/order', { names: [...names] }, { signal })
}

export interface TagPatch {
  color?: string | null
  name?: string
}

export type TagOperationState = 'pending' | 'running' | 'done' | 'failed' | 'cancelled'

export interface TagOperation {
  id: number
  state: TagOperationState
  processed: number
  total: number
  error: string | null
}

export function isTagOperation(value: Tag | TagOperation): value is TagOperation {
  return 'state' in value && 'processed' in value && typeof value.id === 'number'
}

function tagPath(name: string): string {
  return `/tags/${encodeURIComponent(name)}`
}

export function patchTag(
  name: string,
  body: TagPatch,
  signal?: AbortSignal,
): Promise<Tag | TagOperation> {
  return api.patch<Tag | TagOperation>(tagPath(name), body, { signal })
}

export function deleteTag(name: string, signal?: AbortSignal): Promise<TagOperation> {
  return api.delete<TagOperation>(tagPath(name), { signal })
}

export function fetchTagOperation(id: number, signal?: AbortSignal): Promise<TagOperation> {
  return api.get<TagOperation>(`/tags/operations/${id}`, { signal })
}
