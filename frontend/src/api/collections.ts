import { api } from '@/api/client'
import type { Page } from '@/api/client'

export type CollectionSourceType = 'local' | 'external' | 'generated'

export interface Collection {
  id: number
  type: string
  slug: string
  name: string
  description: string | null
  color: string | null
  display_order: number
  source_type: CollectionSourceType
  supported_components: string[]
  calendar_timezone: string | null
  writable: boolean
  etag: string | null
  sync_seq: number
  dav_url: string
  compat_url: string
  resource_count: number
}

export function isReadonlyCollection(
  collection: Pick<Collection, 'source_type' | 'writable'>,
): boolean {
  return (
    collection.source_type === 'external' ||
    collection.source_type === 'generated' ||
    !collection.writable
  )
}

export function fetchCalendars(
  signal?: AbortSignal,
  networkOnly = false,
): Promise<Page<Collection>> {
  return api.get<Page<Collection>>('/calendars', { signal, networkOnly })
}

export function createCalendar(body: { name: string; color?: string | null }): Promise<Collection> {
  return api.post<Collection>('/calendars', body)
}

export function patchCalendar(
  id: number,
  body: {
    name?: string
    color?: string | null
    calendar_timezone?: string | null
  },
): Promise<Collection> {
  return api.patch<Collection>(`/calendars/${id}`, body)
}

export function deleteCalendar(id: number, options?: { force?: boolean }): Promise<void> {
  return api.delete<void>(`/calendars/${id}`, {
    query: options?.force ? { force: true } : undefined,
  })
}

export function fetchAddressbooks(
  signal?: AbortSignal,
  networkOnly = false,
): Promise<Page<Collection>> {
  return api.get<Page<Collection>>('/addressbooks', { signal, networkOnly })
}

export function createAddressbook(body: {
  name: string
  color?: string | null
}): Promise<Collection> {
  return api.post<Collection>('/addressbooks', body)
}

export function patchAddressbook(
  id: number,
  body: {
    name?: string
    color?: string | null
    calendar_timezone?: string | null
  },
): Promise<Collection> {
  return api.patch<Collection>(`/addressbooks/${id}`, body)
}

export function deleteAddressbook(id: number, options?: { force?: boolean }): Promise<void> {
  return api.delete<void>(`/addressbooks/${id}`, {
    query: options?.force ? { force: true } : undefined,
  })
}
