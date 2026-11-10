import type {
  AdminDavCredentialCreatedOut,
  AdminMcpTokenCreatedOut,
  AdminPluginApiTokenCreatedOut,
  AdminWidgetTokenCreatedOut,
} from '@/api/admin'

export type IssuedSecretKind = 'dav' | 'mcp' | 'widget' | 'pluginApi'

export interface IssuedSecret {
  kind: IssuedSecretKind
  secret: string
  label: string
  username: string
  /** DAV short row label — not a password prefix. */
  displayId?: string
  /** MCP/widget token public prefix. */
  prefix?: string
  /** Ready-to-paste board URL with hash token. */
  boardUrl?: string
}

export function issuedSecretFromDav(created: AdminDavCredentialCreatedOut): IssuedSecret {
  return {
    kind: 'dav',
    secret: created.password,
    label: created.label,
    username: created.username,
    displayId: created.display_id,
  }
}

export function issuedSecretFromMcp(created: AdminMcpTokenCreatedOut): IssuedSecret {
  return {
    kind: 'mcp',
    secret: created.token,
    label: created.label,
    username: created.username,
    prefix: created.prefix,
  }
}

export function issuedSecretFromWidget(created: AdminWidgetTokenCreatedOut): IssuedSecret {
  const origin = window.location.origin
  return {
    kind: 'widget',
    secret: created.token,
    label: created.label,
    username: created.username,
    prefix: created.prefix,
    boardUrl: `${origin}/widget#token=${encodeURIComponent(created.token)}&theme=dark`,
  }
}

export function issuedSecretFromPluginApi(created: AdminPluginApiTokenCreatedOut): IssuedSecret {
  return {
    kind: 'pluginApi',
    secret: created.token,
    label: created.label,
    username: created.username,
    prefix: created.prefix,
  }
}

/** Strip one-time fields so a list-row object can never retain the secret. */
export function withoutOneTimeSecret<T extends object>(created: T): Omit<T, 'password' | 'token'> {
  const copy = { ...created } as T & { password?: string; token?: string }
  delete copy.password
  delete copy.token
  return copy
}
