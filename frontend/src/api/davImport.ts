import { api } from '@/api/client'

export type DavImportConflict = 'skip' | 'overwrite' | 'duplicate'

export interface DavImportCalendar {
  href: string
  display_name: string | null
  components: string[]
}

export interface DavImportDiscoverBody {
  base_url: string
  username?: string | null
  password?: string | null
}

export interface DavImportDiscoverResult {
  calendars: DavImportCalendar[]
}

export interface DavImportBody {
  base_url: string
  username?: string | null
  password?: string | null
  remote_href: string
  on_conflict: DavImportConflict
  collection_id?: number | null
  create_collection_name?: string | null
}

export interface DavImportResult {
  collection_id: number
  created: number
  skipped: number
  overwritten: number
  duplicated: number
  failed: number
  errors: string[]
  truncated: boolean
}

export function discoverDavCalendars(body: DavImportDiscoverBody): Promise<DavImportDiscoverResult> {
  return api.post<DavImportDiscoverResult>('/dav-import/discover', body)
}

export function importDavCalendar(body: DavImportBody): Promise<DavImportResult> {
  return api.post<DavImportResult>('/dav-import/import', body)
}
