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

export function fetchTags(signal?: AbortSignal): Promise<Page<Tag>> {
  return api.get<Page<Tag>>('/tags', { signal })
}
