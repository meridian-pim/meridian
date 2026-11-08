import type { components } from '@/api/generated/schema'
import { api, type Page } from '@/api/client'
import { expectedSessionUser } from '@/lib/sessionGuard'

export type ContactListItemOut = components['schemas']['ContactListItemOut']
export type ContactOut = components['schemas']['ContactOut']
export type ContactCreateIn = components['schemas']['ContactCreateIn']
export type ContactPatchIn = components['schemas']['ContactPatchIn']
export type ContactWriteOut = components['schemas']['ContactWriteOut']
export type ContactPhotoWriteOut = components['schemas']['ContactPhotoWriteOut']
export type UnstructuredPropertyOut = components['schemas']['UnstructuredPropertyOut']
export type ContactValueIn = components['schemas']['ContactValueIn']
export type ContactAddressIn = components['schemas']['ContactAddressIn']
export type ContactDateIn = components['schemas']['ContactDateIn']
export type ContactDateKind = components['schemas']['ContactDateKind']
export type ResourceAckOut = components['schemas']['ResourceAckOut']

export interface ContactListParams {
  addressbooks?: readonly number[]
  q?: string
  tags_any?: readonly string[]
  cursor?: string
  limit?: number
}

function contactsListPath(params: ContactListParams): string {
  const qs = new URLSearchParams()
  for (const id of params.addressbooks ?? []) qs.append('addressbooks', String(id))
  if (params.q) qs.set('q', params.q)
  for (const tag of params.tags_any ?? []) qs.append('tags_any', tag)
  if (params.cursor) qs.set('cursor', params.cursor)
  if (params.limit != null) qs.set('limit', String(params.limit))
  const suffix = qs.toString()
  return suffix ? `/contacts?${suffix}` : '/contacts'
}

export function fetchContacts(
  params: ContactListParams = {},
  signal?: AbortSignal,
  networkOnly = false,
): Promise<Page<ContactListItemOut>> {
  return api.get<Page<ContactListItemOut>>(contactsListPath(params), { signal, networkOnly })
}

export function fetchContact(
  id: string | number,
  signal?: AbortSignal,
  networkOnly = false,
): Promise<ContactOut> {
  return api.get<ContactOut>(`/contacts/${id}`, { signal, networkOnly })
}

export function createContact(body: ContactCreateIn): Promise<ContactWriteOut> {
  return api.post<ContactWriteOut>('/contacts', body)
}

export function patchContact(
  id: string | number,
  body: ContactPatchIn,
  etag: string,
): Promise<ContactWriteOut> {
  return api.patch<ContactWriteOut>(`/contacts/${id}`, body, { ifMatch: etag })
}

export function deleteContact(id: string | number, etag: string): Promise<void> {
  return api.delete<void>(`/contacts/${id}`, { ifMatch: etag })
}

export function restoreContact(id: string | number): Promise<ResourceAckOut> {
  return api.post<ResourceAckOut>(`/trash/contact/${id}/restore`)
}

export function contactPhotoPath(id: string | number, cacheKey?: string): string {
  const base = `/api/v1/contacts/${id}/photo`
  const params = new URLSearchParams()
  if (cacheKey) params.set('v', cacheKey)
  const expectedUser = expectedSessionUser()
  if (expectedUser != null) params.set('_meridian_user', String(expectedUser))
  const suffix = params.toString()
  return suffix ? `${base}?${suffix}` : base
}

export function uploadContactPhoto(
  id: string | number,
  blob: Blob,
  etag: string,
): Promise<ContactPhotoWriteOut> {
  return api.upload<ContactPhotoWriteOut>(`/contacts/${id}/photo`, blob, {
    method: 'PUT',
    ifMatch: etag,
  })
}

export function deleteContactPhoto(id: string | number, etag: string): Promise<void> {
  return api.delete<void>(`/contacts/${id}/photo`, { ifMatch: etag })
}
