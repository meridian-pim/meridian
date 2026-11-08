/**
 * 系统端点。注意它们不在 /api/v1 下（见 docs/04-url-namespace.md 第 1 节），
 * 因此直接用 fetch 而不走 client.ts 的 BASE 前缀。
 */

import { normalizeFetchError } from '@/api/client'

export interface VersionInfo {
  name: string
  version: string
  base_url: string
  dev_watermark: boolean
  python?: string | null
  platform?: string | null
  hostname?: string | null
  git_commit?: string | null
}

export async function fetchVersion(): Promise<VersionInfo> {
  let response: Response
  try {
    response = await fetch('/version', {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    })
  } catch (error) {
    throw normalizeFetchError(error)
  }
  if (!response.ok) throw new Error(`无法获取版本信息（HTTP ${response.status}）`)
  return (await response.json()) as VersionInfo
}

export async function fetchHealth(): Promise<boolean> {
  try {
    const response = await fetch('/health')
    return response.ok
  } catch {
    return false
  }
}
