import { api, type Page } from '@/api/client'
import type { components, operations } from '@/api/generated/schema'

export type ExternalSourceOut = components['schemas']['ExternalSourceOut']
export type ExternalSourceCreateIn = components['schemas']['ExternalSourceCreateIn']
export type ExternalSourcePatchIn = components['schemas']['ExternalSourcePatchIn']
export type ExternalCollectionOut = components['schemas']['ExternalCollectionOut']
export type ConnectionTestIn = components['schemas']['ConnectionTestIn']
export type ConnectionTestOut = components['schemas']['ConnectionTestOut']
export type SyncEnqueueOut = components['schemas']['SyncEnqueueOut']
export type SyncRunOut = components['schemas']['AdminSyncRunOut']
export type SyncRunOutcome = components['schemas']['AdminSyncRunOutcome']
export type SourceRunsQuery = NonNullable<
  operations['list_external_sync_runs_api_v1_external_sources__source_id__runs_get']['parameters']['query']
>

function asPage<T>(page: { items: T[]; next_cursor?: string | null }): Page<T> {
  return { items: page.items, next_cursor: page.next_cursor ?? null }
}

export function fetchExternalSources(signal?: AbortSignal): Promise<Page<ExternalSourceOut>> {
  return api
    .get<components['schemas']['PageOut_ExternalSourceOut_']>('/external-sources', { signal })
    .then(asPage)
}

export function createExternalSource(body: ExternalSourceCreateIn): Promise<ExternalSourceOut> {
  return api.post<ExternalSourceOut>('/external-sources', body)
}

export function patchExternalSource(
  sourceId: number,
  body: ExternalSourcePatchIn,
): Promise<ExternalSourceOut> {
  return api.patch<ExternalSourceOut>(`/external-sources/${sourceId}`, body)
}

export function deleteExternalSource(sourceId: number): Promise<void> {
  return api.delete<void>(`/external-sources/${sourceId}`)
}

export function testExternalConnection(body: ConnectionTestIn): Promise<ConnectionTestOut> {
  return api.post<ConnectionTestOut>('/external-sources/test-connection', body)
}

export function fetchExternalCollections(
  sourceId: number,
  signal?: AbortSignal,
): Promise<Page<ExternalCollectionOut>> {
  return api
    .get<components['schemas']['PageOut_ExternalCollectionOut_']>(
      `/external-sources/${sourceId}/collections`,
      {
        signal,
      },
    )
    .then(asPage)
}

export function patchExternalCollection(
  sourceId: number,
  collectionId: number,
  enabled: boolean,
): Promise<ExternalCollectionOut> {
  return api.patch<ExternalCollectionOut>(
    `/external-sources/${sourceId}/collections/${collectionId}`,
    { enabled },
  )
}

export function enqueueExternalSync(sourceId: number): Promise<SyncEnqueueOut> {
  return api.post<SyncEnqueueOut>(`/external-sources/${sourceId}/sync`)
}

export function fetchSourceRuns(
  sourceId: number,
  query: SourceRunsQuery,
  signal?: AbortSignal,
): Promise<Page<SyncRunOut>> {
  return api
    .get<components['schemas']['PageOut_AdminSyncRunOut_']>(`/external-sources/${sourceId}/runs`, {
      query,
      signal,
    })
    .then(asPage)
}
