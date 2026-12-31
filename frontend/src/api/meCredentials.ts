import { api } from '@/api/client'
import type { Page } from '@/api/client'

export type MeCredentialKind = 'dav' | 'mcp' | 'widget' | 'pluginApi'

export interface MeCredentialOut {
  id: number
  public_id: string
  key_version: number
  label: string
  created_at: string
  last_used_at: string | null
  expires_at: string | null
  revoked_at: string | null
  display_id?: string | null
  prefix?: string | null
  show_original?: boolean
  allowed_cidrs?: string
  scope_version?: number
  legacy?: boolean
  scopes?: string[]
  last_used_ip?: string | null
  last_used_user_agent?: string | null
  last_used_route?: string | null
}

export interface MeCredentialCreateIn {
  label: string
  expires_at: string | null
  show_original?: boolean
  allowed_cidrs?: string
  scopes?: string[]
}

export interface MeCredentialCreatedOut extends MeCredentialOut {
  password?: string
  token?: string
}

export interface MePluginApiPermissionOut {
  plugin_id: string
  key: string
  scope: string
  title: string
  description: string
}

export interface MePluginApiPermissionsOut {
  items: MePluginApiPermissionOut[]
}

export interface MeCredentialsQuery {
  cursor?: string | null
  include_revoked?: boolean
}

const paths: Record<MeCredentialKind, string> = {
  dav: '/me/dav-credentials',
  mcp: '/me/mcp-tokens',
  widget: '/me/widget-tokens',
  pluginApi: '/me/plugin-api-tokens',
}

export function fetchMyCredentials(
  kind: MeCredentialKind,
  query?: MeCredentialsQuery,
  signal?: AbortSignal,
): Promise<Page<MeCredentialOut>> {
  return api.get<Page<MeCredentialOut>>(paths[kind], {
    query: query ? { ...query } : undefined,
    signal,
  })
}

export function createMyCredential(
  kind: MeCredentialKind,
  body: MeCredentialCreateIn,
): Promise<MeCredentialCreatedOut> {
  return api.post<MeCredentialCreatedOut>(paths[kind], body)
}

export function revokeMyCredential(
  kind: MeCredentialKind,
  credentialId: string,
  version: number,
): Promise<void> {
  return api.delete<void>(`${paths[kind]}/${credentialId}`, {
    ifMatch: `"${version}"`,
    networkOnly: true,
  })
}

export function patchMyCredentialShowOriginal(
  kind: 'dav' | 'mcp',
  credentialId: string,
  showOriginal: boolean,
): Promise<MeCredentialOut> {
  return api.patch<MeCredentialOut>(`${paths[kind]}/${credentialId}`, {
    show_original: showOriginal,
  })
}

export function fetchMyPluginApiPermissions(
  signal?: AbortSignal,
): Promise<MePluginApiPermissionsOut> {
  return api.get<MePluginApiPermissionsOut>('/me/plugin-api-permissions', { signal })
}

export interface MeTokenUsage {
  created_at: string
  ip: string | null
  user_agent: string | null
  route: string | null
}

export function fetchMyTokenUsage(tokenId: string | number): Promise<{ items: MeTokenUsage[] }> {
  return api.get(`/me/plugin-api-tokens/${tokenId}/usage`, { networkOnly: true })
}

export function rotateMyToken(
  kind: MeCredentialKind,
  tokenId: string,
  version: number,
): Promise<MeCredentialCreatedOut> {
  return api.post(`${paths[kind]}/${tokenId}/rotate`, undefined, {
    ifMatch: `"${version}"`,
    networkOnly: true,
  })
}

export function fetchMcpPermissions(): Promise<Record<string, string>> {
  return api.get('/me/mcp-permissions', { networkOnly: true })
}

export function updateMcpScopes(row: MeCredentialOut, scopes: string[]): Promise<void> {
  return api.put(
    '/me/mcp-tokens/' + row.public_id + '/scopes',
    { scopes, scope_version: row.scope_version },
    { ifMatch: '"' + row.key_version + '"', networkOnly: true },
  )
}
