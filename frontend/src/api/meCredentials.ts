import { api } from '@/api/client'
import type { Page } from '@/api/client'

export type MeCredentialKind = 'dav' | 'mcp' | 'widget' | 'pluginApi'

export interface MeCredentialOut {
  id: number
  label: string
  created_at: string
  last_used_at: string | null
  expires_at: string | null
  revoked_at: string | null
  display_id?: string | null
  prefix?: string | null
  show_original?: boolean
  allowed_cidrs?: string
  scopes?: string[]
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

export function revokeMyCredential(kind: MeCredentialKind, credentialId: number): Promise<void> {
  return api.delete<void>(`${paths[kind]}/${credentialId}`)
}

export function patchMyCredentialShowOriginal(
  kind: 'dav' | 'mcp',
  credentialId: number,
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
