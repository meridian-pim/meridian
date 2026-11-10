import { api } from '@/api/client'
import type { Page } from '@/api/client'
import type { components, operations } from '@/api/generated/schema'
import { beginRestartWait } from '@/components/admin/restartWait'

export type AdminSystemOut = components['schemas']['AdminSystemOut']
export type AdminSettingsOut = components['schemas']['AdminSettingsOut']
export type AdminSettingOut = components['schemas']['AdminSettingOut']
export type AdminSettingWriteIn = components['schemas']['AdminSettingWriteIn']
export type AdminSettingsPatchIn = components['schemas']['AdminSettingsPatchIn']
export type AdminRestartOut = components['schemas']['AdminRestartOut']
export type AdminJobsOut = components['schemas']['AdminJobsOut']
export type AdminJobDescriptorOut = components['schemas']['AdminJobDescriptorOut']
export type AdminJobQueueItemOut = components['schemas']['AdminJobQueueItemOut']
export type AdminJobRunOut = components['schemas']['AdminJobRunOut']
export type AdminJobEnqueueIn = components['schemas']['AdminJobEnqueueIn']
export type AdminUserOut = components['schemas']['AdminUserOut']
export type AdminUserCreateIn = components['schemas']['AdminUserCreateIn']
export type AdminUserPatchIn = components['schemas']['AdminUserPatchIn']
export type AdminPasswordResetIn = components['schemas']['AdminPasswordResetIn']
export type AdminDavCredentialOut = components['schemas']['AdminDavCredentialOut']
export type AdminDavCredentialCreatedOut = components['schemas']['AdminDavCredentialCreatedOut']
export type AdminDavCredentialCreateIn = components['schemas']['AdminDavCredentialCreateIn']
export type AdminDavCredentialPatchIn = components['schemas']['AdminDavCredentialPatchIn']
export type AdminMcpTokenOut = components['schemas']['AdminMcpTokenOut']
export type AdminMcpTokenCreatedOut = components['schemas']['AdminMcpTokenCreatedOut']
export type AdminMcpTokenCreateIn = components['schemas']['AdminMcpTokenCreateIn']
export type AdminMcpTokenPatchIn = components['schemas']['AdminMcpTokenPatchIn']
export type AdminWidgetTokenOut = components['schemas']['AdminWidgetTokenOut']
export type AdminWidgetTokenCreatedOut = components['schemas']['AdminWidgetTokenCreatedOut']
export type AdminWidgetTokenCreateIn = components['schemas']['AdminWidgetTokenCreateIn']
export type AdminPluginApiPermissionOut = components['schemas']['AdminPluginApiPermissionOut']
export type AdminPluginApiPermissionsOut = components['schemas']['AdminPluginApiPermissionsOut']
export type AdminPluginApiTokenOut = components['schemas']['AdminPluginApiTokenOut']
export type AdminPluginApiTokenCreateIn = components['schemas']['AdminPluginApiTokenCreateIn']
export type AdminPluginApiTokenCreatedOut = components['schemas']['AdminPluginApiTokenCreatedOut']
export type AdminAuditEntryOut = components['schemas']['AdminAuditEntryOut']
export type AdminHistoryEntryOut = components['schemas']['AdminHistoryEntryOut']
export type AdminHistoryRestoreOut = components['schemas']['AdminHistoryRestoreOut']
export type AdminCollectionOut = components['schemas']['AdminCollectionOut']
export type AdminHistorySource = components['schemas']['AdminHistorySource']
export type AdminHistoryChangeType = components['schemas']['AdminHistoryChangeType']
export type AdminResourceKind = components['schemas']['AdminResourceKind']
export type AdminResourceOut = components['schemas']['AdminResourceOut']
export type AdminCollectionKind = components['schemas']['AdminCollectionKind']
export type AdminCollectionSource = components['schemas']['AdminCollectionSource']
export type AdminSyncRunOut = components['schemas']['AdminSyncRunOut']
export type AdminSyncRunOutcome = components['schemas']['AdminSyncRunOutcome']
export type AdminDavClientOut = components['schemas']['AdminDavClientOut']
export type AdminDavClientProfile = components['schemas']['AdminDavClientProfile']
export type AdminRateLimitLockOut = components['schemas']['AdminRateLimitLockOut']
export type ExternalSourceOut = components['schemas']['ExternalSourceOut']
export type ExternalSourceCreateIn = components['schemas']['ExternalSourceCreateIn']
export type ExternalSourcePatchIn = components['schemas']['ExternalSourcePatchIn']
export type ExternalCollectionOut = components['schemas']['ExternalCollectionOut']
export type ConnectionTestIn = components['schemas']['ConnectionTestIn']
export type ConnectionTestOut = components['schemas']['ConnectionTestOut']
export type SyncEnqueueOut = components['schemas']['SyncEnqueueOut']
export type CollectionCreateIn = components['schemas']['CollectionCreateIn']
export type CollectionPatchIn = components['schemas']['CollectionPatchIn']
export type CollectionOut = components['schemas']['CollectionOut']
export type SettingScalar = components['schemas']['SettingScalar']

export type AdminUsersQuery = NonNullable<
  operations['admin_list_users_api_v1_admin_users_get']['parameters']['query']
>
export type AdminJobsQuery = NonNullable<
  operations['admin_list_jobs_api_v1_admin_jobs_get']['parameters']['query']
>
export type AdminDavCredentialsQuery = NonNullable<
  operations['admin_list_dav_credentials_api_v1_admin_dav_credentials_get']['parameters']['query']
>
export type AdminMcpTokensQuery = NonNullable<
  operations['admin_list_mcp_tokens_api_v1_admin_mcp_tokens_get']['parameters']['query']
>
export type AdminWidgetTokensQuery = NonNullable<
  operations['admin_list_widget_tokens_api_v1_admin_widget_tokens_get']['parameters']['query']
>
export type AdminPluginApiTokensQuery = NonNullable<
  operations['admin_list_plugin_api_tokens_api_v1_admin_plugin_api_tokens_get']['parameters']['query']
>
export type AdminAuditQuery = NonNullable<
  operations['admin_list_audit_api_v1_admin_audit_get']['parameters']['query']
>
export type AdminHistoryQuery = NonNullable<
  operations['admin_list_history_api_v1_admin_history_get']['parameters']['query']
>
export type AdminCollectionsQuery = NonNullable<
  operations['admin_list_collections_api_v1_admin_collections_get']['parameters']['query']
>
export type DavRequestLogOut = components['schemas']['DavRequestLogOut']
export type AdminDavRequestsQuery = NonNullable<
  operations['admin_list_dav_requests_api_v1_admin_dav_requests_get']['parameters']['query']
>
export type ErrorLogOut = components['schemas']['ErrorLogOut']
export type ErrorLogLevel = components['schemas']['ErrorLogLevel']
export type ErrorLogSource = components['schemas']['ErrorLogSource']
export type AdminErrorLogsQuery = NonNullable<
  operations['admin_list_error_logs_api_v1_admin_error_logs_get']['parameters']['query']
>
export type AdminSyncRunsQuery = NonNullable<
  operations['admin_list_sync_runs_api_v1_admin_sync_runs_get']['parameters']['query']
>
export type AdminDavClientsQuery = NonNullable<
  operations['admin_list_dav_clients_api_v1_admin_dav_clients_get']['parameters']['query']
>
export type AdminRateLimitLocksQuery = NonNullable<
  operations['admin_list_rate_limit_locks_api_v1_admin_rate_limit_locks_get']['parameters']['query']
>

/** Setting key for DAV request logging. Absent from the registry until that vertical lands. */
export const DAV_DEBUG_SETTING_KEY = 'dav.debug_log'

function asPage<T>(page: { items: T[]; next_cursor?: string | null }): Page<T> {
  return { items: page.items, next_cursor: page.next_cursor ?? null }
}

export function fetchAdminSystem(signal?: AbortSignal): Promise<AdminSystemOut> {
  return api.get<AdminSystemOut>('/admin/system', { signal })
}

export function fetchAdminSettings(signal?: AbortSignal): Promise<AdminSettingsOut> {
  return api.get<AdminSettingsOut>('/admin/settings', { signal })
}

export function patchAdminSettings(body: AdminSettingsPatchIn): Promise<AdminSettingsOut> {
  return api.patch<AdminSettingsOut>('/admin/settings', body)
}

export async function enqueueAdminRestart(): Promise<AdminRestartOut> {
  const result = await api.post<AdminRestartOut>('/admin/restart', { confirm: 'restart' })
  beginRestartWait()
  return result
}

export function isDavDebugEnabled(settings: AdminSettingsOut | undefined): boolean {
  const row = settings?.items.find((item) => item.key === DAV_DEBUG_SETTING_KEY)
  return row?.value === true
}

export function fetchAdminJobs(
  query?: AdminJobsQuery,
  signal?: AbortSignal,
): Promise<AdminJobsOut> {
  return api.get<AdminJobsOut>('/admin/jobs', { query, signal })
}

export function fetchAdminJobRun(
  runId: number,
  query?: { include_hidden?: boolean },
  signal?: AbortSignal,
): Promise<AdminJobRunOut> {
  return api.get<AdminJobRunOut>(`/admin/jobs/runs/${runId}`, { query, signal })
}

export function fetchAdminJobQueueItem(
  queueId: number,
  query?: { include_hidden?: boolean },
  signal?: AbortSignal,
): Promise<AdminJobQueueItemOut> {
  return api.get<AdminJobQueueItemOut>(`/admin/jobs/queue/${queueId}`, { query, signal })
}

export function enqueueAdminJob(body: AdminJobEnqueueIn): Promise<AdminJobQueueItemOut> {
  return api.post<AdminJobQueueItemOut>('/admin/jobs', body)
}

export function cancelAdminJob(queueId: number): Promise<AdminJobQueueItemOut> {
  return api.post<AdminJobQueueItemOut>(`/admin/jobs/${queueId}/cancel`)
}

export function retryAdminJob(queueId: number): Promise<AdminJobQueueItemOut> {
  return api.post<AdminJobQueueItemOut>(`/admin/jobs/${queueId}/retry`)
}

export function fetchAdminUsers(
  query?: AdminUsersQuery,
  signal?: AbortSignal,
): Promise<Page<AdminUserOut>> {
  return api
    .get<components['schemas']['PageOut_AdminUserOut_']>('/admin/users', { query, signal })
    .then(asPage)
}

export function createAdminUser(body: AdminUserCreateIn): Promise<AdminUserOut> {
  return api.post<AdminUserOut>('/admin/users', body)
}

export function fetchAdminUser(userId: number, signal?: AbortSignal): Promise<AdminUserOut> {
  return api.get<AdminUserOut>(`/admin/users/${userId}`, { signal })
}

export function patchAdminUser(userId: number, body: AdminUserPatchIn): Promise<AdminUserOut> {
  return api.patch<AdminUserOut>(`/admin/users/${userId}`, body)
}

export function deleteAdminUser(userId: number): Promise<void> {
  return api.delete<void>(`/admin/users/${userId}`)
}

export function resetAdminUserPassword(
  userId: number,
  body: AdminPasswordResetIn,
): Promise<AdminUserOut> {
  return api.post<AdminUserOut>(`/admin/users/${userId}/password`, body)
}

export function fetchAdminDavCredentials(
  query?: AdminDavCredentialsQuery,
  signal?: AbortSignal,
): Promise<Page<AdminDavCredentialOut>> {
  return api
    .get<components['schemas']['PageOut_AdminDavCredentialOut_']>('/admin/dav-credentials', {
      query,
      signal,
    })
    .then(asPage)
}

export function createAdminDavCredential(
  body: AdminDavCredentialCreateIn,
): Promise<AdminDavCredentialCreatedOut> {
  return api.post<AdminDavCredentialCreatedOut>('/admin/dav-credentials', body)
}

export function patchAdminDavCredential(
  credentialId: number,
  body: AdminDavCredentialPatchIn,
): Promise<AdminDavCredentialOut> {
  return api.patch<AdminDavCredentialOut>(`/admin/dav-credentials/${credentialId}`, body)
}

export function revokeAdminDavCredential(credentialId: number): Promise<void> {
  return api.delete<void>(`/admin/dav-credentials/${credentialId}`)
}

export function fetchAdminMcpTokens(
  query?: AdminMcpTokensQuery,
  signal?: AbortSignal,
): Promise<Page<AdminMcpTokenOut>> {
  return api
    .get<components['schemas']['PageOut_AdminMcpTokenOut_']>('/admin/mcp-tokens', { query, signal })
    .then(asPage)
}

export function createAdminMcpToken(body: AdminMcpTokenCreateIn): Promise<AdminMcpTokenCreatedOut> {
  return api.post<AdminMcpTokenCreatedOut>('/admin/mcp-tokens', body)
}

export function patchAdminMcpToken(
  tokenId: number,
  body: AdminMcpTokenPatchIn,
): Promise<AdminMcpTokenOut> {
  return api.patch<AdminMcpTokenOut>(`/admin/mcp-tokens/${tokenId}`, body)
}

export function revokeAdminMcpToken(tokenId: number): Promise<void> {
  return api.delete<void>(`/admin/mcp-tokens/${tokenId}`)
}

export function fetchAdminWidgetTokens(
  query?: AdminWidgetTokensQuery,
  signal?: AbortSignal,
): Promise<Page<AdminWidgetTokenOut>> {
  return api
    .get<components['schemas']['PageOut_AdminWidgetTokenOut_']>('/admin/widget-tokens', {
      query,
      signal,
    })
    .then(asPage)
}

export function createAdminWidgetToken(
  body: AdminWidgetTokenCreateIn,
): Promise<AdminWidgetTokenCreatedOut> {
  return api.post<AdminWidgetTokenCreatedOut>('/admin/widget-tokens', body)
}

export function revokeAdminWidgetToken(tokenId: number): Promise<void> {
  return api.delete<void>(`/admin/widget-tokens/${tokenId}`)
}

export function fetchAdminPluginApiPermissions(
  signal?: AbortSignal,
): Promise<AdminPluginApiPermissionsOut> {
  return api.get<AdminPluginApiPermissionsOut>('/admin/plugin-api-permissions', { signal })
}

export function fetchAdminPluginApiTokens(
  query?: AdminPluginApiTokensQuery,
  signal?: AbortSignal,
): Promise<Page<AdminPluginApiTokenOut>> {
  return api
    .get<components['schemas']['PageOut_AdminPluginApiTokenOut_']>('/admin/plugin-api-tokens', {
      query,
      signal,
    })
    .then(asPage)
}

export function createAdminPluginApiToken(
  body: AdminPluginApiTokenCreateIn,
): Promise<AdminPluginApiTokenCreatedOut> {
  return api.post<AdminPluginApiTokenCreatedOut>('/admin/plugin-api-tokens', body)
}

export function revokeAdminPluginApiToken(tokenId: number): Promise<void> {
  return api.delete<void>(`/admin/plugin-api-tokens/${tokenId}`)
}

export function fetchAdminAudit(
  query?: AdminAuditQuery,
  signal?: AbortSignal,
): Promise<Page<AdminAuditEntryOut>> {
  return api
    .get<components['schemas']['PageOut_AdminAuditEntryOut_']>('/admin/audit', { query, signal })
    .then(asPage)
}

export function fetchAdminHistory(
  query?: AdminHistoryQuery,
  signal?: AbortSignal,
): Promise<Page<AdminHistoryEntryOut>> {
  return api
    .get<components['schemas']['PageOut_AdminHistoryEntryOut_']>('/admin/history', {
      query,
      signal,
    })
    .then(asPage)
}

export function restoreAdminHistory(
  resourceId: number,
  versionNo: number,
): Promise<AdminHistoryRestoreOut> {
  return api.post<AdminHistoryRestoreOut>(`/admin/history/${resourceId}/${versionNo}/restore`)
}

export function fetchAdminCollections(
  query?: AdminCollectionsQuery,
  signal?: AbortSignal,
): Promise<Page<AdminCollectionOut>> {
  return api
    .get<components['schemas']['PageOut_AdminCollectionOut_']>('/admin/collections', {
      query,
      signal,
    })
    .then(asPage)
}

export function deleteAdminCollection(
  collectionId: number,
  options?: { force?: boolean },
): Promise<void> {
  return api.delete<void>(`/admin/collections/${collectionId}`, {
    query: options?.force ? { force: true } : undefined,
  })
}

export function restoreAdminCollection(collectionId: number): Promise<AdminCollectionOut> {
  return api.post<AdminCollectionOut>(`/admin/collections/${collectionId}/restore`)
}

export function fetchAdminResource(
  resourceId: number,
  signal?: AbortSignal,
): Promise<AdminResourceOut> {
  return api.get<AdminResourceOut>(`/admin/resources/${resourceId}`, { signal })
}

export function fetchAdminSyncRuns(
  query?: AdminSyncRunsQuery,
  signal?: AbortSignal,
): Promise<Page<AdminSyncRunOut>> {
  return api
    .get<components['schemas']['PageOut_AdminSyncRunOut_']>('/admin/sync-runs', { query, signal })
    .then(asPage)
}

export function fetchAdminDavClients(
  query?: AdminDavClientsQuery,
  signal?: AbortSignal,
): Promise<Page<AdminDavClientOut>> {
  return api
    .get<components['schemas']['PageOut_AdminDavClientOut_']>('/admin/dav-clients', {
      query,
      signal,
    })
    .then(asPage)
}

export function fetchAdminRateLimitLocks(
  query?: AdminRateLimitLocksQuery,
  signal?: AbortSignal,
): Promise<Page<AdminRateLimitLockOut>> {
  return api
    .get<components['schemas']['PageOut_AdminRateLimitLockOut_']>('/admin/rate-limit-locks', {
      query,
      signal,
    })
    .then(asPage)
}

export function fetchAdminDavRequests(
  query?: AdminDavRequestsQuery,
  signal?: AbortSignal,
): Promise<Page<DavRequestLogOut>> {
  return api
    .get<components['schemas']['PageOut_DavRequestLogOut_']>('/admin/dav-requests', {
      query,
      signal,
      // 开关关闭时该接口 403，但调用者仍是管理员，不能当成踢出 /admin。
      skipForbiddenHandler: true,
    })
    .then(asPage)
}

export function fetchAdminErrorLogs(
  query?: AdminErrorLogsQuery,
  signal?: AbortSignal,
): Promise<Page<ErrorLogOut>> {
  return api
    .get<components['schemas']['PageOut_ErrorLogOut_']>('/admin/error-logs', { query, signal })
    .then(asPage)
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

export function createOwnedCalendar(body: CollectionCreateIn): Promise<CollectionOut> {
  return api.post<CollectionOut>('/calendars', body)
}

export function createOwnedAddressbook(body: CollectionCreateIn): Promise<CollectionOut> {
  return api.post<CollectionOut>('/addressbooks', body)
}

export function patchOwnedCalendar(id: number, body: CollectionPatchIn): Promise<CollectionOut> {
  return api.patch<CollectionOut>(`/calendars/${id}`, body)
}

export function patchOwnedAddressbook(id: number, body: CollectionPatchIn): Promise<CollectionOut> {
  return api.patch<CollectionOut>(`/addressbooks/${id}`, body)
}

export function deleteOwnedCalendar(id: number): Promise<void> {
  return api.delete<void>(`/calendars/${id}`)
}

export function deleteOwnedAddressbook(id: number): Promise<void> {
  return api.delete<void>(`/addressbooks/${id}`)
}
