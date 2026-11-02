/**
 * DAV 请求日志：筛选、正文展示、开关关闭时的 403 识别。
 *
 * 请求/响应体含日程与联系人全文：不要 console.log，不要放进 query key，
 * 不要放进 Pinia。详情只活在当前打开的面板里。
 */
import { isApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'

/** 与后端 `decode_capped` 追加的标记一致。 */
export const DAV_BODY_TRUNCATION_MARKER = '\n[truncated]' as const

export type DavRequestLogFilters = {
  user_id?: number
  method?: string
  status_code?: number
  path?: string
  since?: string
  until?: string
}

export type FormattedDavBody = {
  empty: boolean
  truncated: boolean
  xml: boolean
  display: string
}

export function isDavDebugForbidden(error: unknown): boolean {
  return isApiError(error) && error.status === 403
}

export function isDavBodyTruncated(body: string): boolean {
  return body.endsWith(DAV_BODY_TRUNCATION_MARKER)
}

export function formatDavBody(body: string): FormattedDavBody {
  if (body === '') {
    return { empty: true, truncated: false, xml: false, display: '' }
  }
  const truncated = isDavBodyTruncated(body)
  const source = truncated ? body.slice(0, -DAV_BODY_TRUNCATION_MARKER.length) : body
  if (source === '') {
    return { empty: true, truncated, xml: false, display: '' }
  }
  if (!looksLikeXml(source)) {
    return { empty: false, truncated, xml: false, display: source }
  }
  return { empty: false, truncated, xml: true, display: prettyPrintXml(source) }
}

function looksLikeXml(text: string): boolean {
  return text.trimStart().startsWith('<')
}

/**
 * 只做缩进，不走 DOMParser / 严格 XML 解析。
 * 截断文档、ICS/vCard、半截标签都不得抛错，格式化失败则退回原文。
 */
function prettyPrintXml(xml: string): string {
  try {
    const indented = indentXmlTags(xml)
    return indented.length > 0 ? indented : xml
  } catch {
    return xml
  }
}

function indentXmlTags(xml: string): string {
  const pad = '  '
  let depth = 0
  let out = ''
  const tokens = xml.split(/(<[^>]+>)/g)
  for (const token of tokens) {
    // nosemgrep: eslint.detect-possible-timing-attacks, nodejs_scan.javascript-crypto-rule-node_timing_attack
    if (token === '') continue
    if (!token.startsWith('<')) {
      out += token
      continue
    }
    const selfClosing = token.endsWith('/>') || token.startsWith('<?') || token.startsWith('<!')
    const closing = token.startsWith('</')
    if (closing) depth = Math.max(depth - 1, 0)
    const prefix = out.length === 0 ? '' : '\n'
    out += `${prefix}${pad.repeat(depth)}${token}`
    if (!closing && !selfClosing) depth += 1
  }
  return out
}

export function davStatusClass(status: number): string {
  if (status >= 200 && status < 300) return 'text-success'
  if (status >= 400 && status < 500) return 'text-warning'
  if (status >= 500) return 'text-danger'
  return 'text-content-muted'
}

export function davRequestLogRangeInvalid(filters: DavRequestLogFilters): boolean {
  if (!filters.since || !filters.until) return false
  const since = Date.parse(filters.since)
  const until = Date.parse(filters.until)
  if (Number.isNaN(since) || Number.isNaN(until)) return false
  return until <= since
}

function firstQueryValue(value: unknown): string | null {
  if (typeof value === 'string') return value
  if (Array.isArray(value) && typeof value[0] === 'string') return value[0]
  return null
}

function parseIntParam(raw: string | null): number | undefined {
  if (raw == null || raw === '') return undefined
  const n = Number(raw)
  if (!Number.isInteger(n)) return undefined
  return n
}

export function parseDavRequestLogQuery(query: Record<string, unknown>): DavRequestLogFilters {
  const filters: DavRequestLogFilters = {}
  const userId = parseIntParam(firstQueryValue(query.user_id))
  if (userId != null) filters.user_id = userId
  const method = firstQueryValue(query.method)?.trim()
  if (method) filters.method = method
  const status = parseIntParam(firstQueryValue(query.status_code))
  if (status != null) filters.status_code = status
  const path = firstQueryValue(query.path)?.trim()
  if (path) filters.path = path
  const since = firstQueryValue(query.since)?.trim()
  if (since) filters.since = since
  const until = firstQueryValue(query.until)?.trim()
  if (until) filters.until = until
  return filters
}

export function serializeDavRequestLogQuery(filters: DavRequestLogFilters): Record<string, string> {
  const query: Record<string, string> = {}
  if (filters.user_id != null) query.user_id = String(filters.user_id)
  if (filters.method) query.method = filters.method
  if (filters.status_code != null) query.status_code = String(filters.status_code)
  if (filters.path) query.path = filters.path
  if (filters.since) query.since = filters.since
  if (filters.until) query.until = filters.until
  return query
}

/** Query key 只含筛选字段，不含 cursor / 正文。 */
export function davRequestLogListKey(filters: DavRequestLogFilters) {
  const params: Record<string, string | number> = {}
  if (filters.user_id != null) params.user_id = filters.user_id
  if (filters.method) params.method = filters.method
  if (filters.status_code != null) params.status_code = filters.status_code
  if (filters.path) params.path = filters.path
  if (filters.since) params.since = filters.since
  if (filters.until) params.until = filters.until
  return queryKeys.admin.davRequests.list(params)
}

export function isoToDatetimeLocal(iso: string | undefined): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function datetimeLocalToIso(value: string): string | undefined {
  if (!value) return undefined
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return undefined
  return date.toISOString()
}
