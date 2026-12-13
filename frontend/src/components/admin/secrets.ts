export type IssuedSecretKind = 'dav' | 'mcp' | 'widget' | 'pluginApi'

export interface IssuedSecret {
  kind: IssuedSecretKind
  secret: string
  label: string
  username?: string
  /** DAV short row label — not a password prefix. */
  displayId?: string
  /** MCP/widget token public prefix. */
  prefix?: string
  /** Ready-to-paste board URL with hash token. */
  boardUrl?: string
}
