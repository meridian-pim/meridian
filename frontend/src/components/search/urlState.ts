import type { SearchKind } from '@/api/search'
import { isPriorityBand, type PriorityBand } from '@/components/tasks/priority'
import { dayBoundsIso } from '@/lib/datetime'

export const SEARCH_KINDS: readonly SearchKind[] = ['event', 'task', 'contact', 'time_record']

/** `plugin_<id>_<name>`，与后端 PLUGIN_ID_RE 一致。 */
const PLUGIN_KIND = /^plugin_[a-z][a-z0-9_]*_[a-z][a-z0-9_]*$/

export type SearchUrlKind = SearchKind | (string & {})

export type SearchStatus = '' | 'todo' | 'done'
export type SearchPriorityOp = 'eq' | 'gt' | 'lt' | 'range'

export interface SearchUrlState {
  q: string
  kinds: SearchUrlKind[]
  calendarIds: number[]
  tags: string[]
  after: string
  before: string
  statuses: Exclude<SearchStatus, ''>[]
  priorityBands: PriorityBand[]
  status: SearchStatus
  priorityOp: SearchPriorityOp
  priorityBand: PriorityBand | ''
  priorityBandTo: PriorityBand | ''
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/
const PRIORITY_OPS: readonly SearchPriorityOp[] = ['eq', 'gt', 'lt', 'range']

const BAND_ICAL: Record<PriorityBand, readonly [number, number]> = {
  none: [0, 0],
  high: [1, 4],
  medium: [5, 5],
  low: [6, 9],
}

/** `>` 高 / `<` 低：无结果（min > max）。 */
const EMPTY_PRIORITY = { priority_min: 1, priority_max: 0 } as const

export interface PriorityMinMax {
  priority_min: number
  priority_max: number
}

export function priorityBandToMinMax(
  op: SearchPriorityOp,
  band: PriorityBand | '',
  bandTo: PriorityBand | '' = '',
): PriorityMinMax | null {
  if (!band) return null
  if (op === 'eq') {
    const [priority_min, priority_max] = BAND_ICAL[band]
    return { priority_min, priority_max }
  }
  if (op === 'gt') {
    const lo = BAND_ICAL[band][0]
    if (lo <= 0) return { priority_min: 1, priority_max: 9 }
    if (lo <= 1) return { ...EMPTY_PRIORITY }
    return { priority_min: 1, priority_max: lo - 1 }
  }
  if (op === 'lt') {
    const hi = BAND_ICAL[band][1]
    if (hi <= 0 || hi >= 9) return { ...EMPTY_PRIORITY }
    return { priority_min: hi + 1, priority_max: 9 }
  }
  if (!bandTo) return null
  const a = BAND_ICAL[band]
  const b = BAND_ICAL[bandTo]
  return {
    priority_min: Math.min(a[0], b[0]),
    priority_max: Math.max(a[1], b[1]),
  }
}

function firstQueryValue(value: unknown): string | null {
  if (typeof value === 'string') return value
  if (Array.isArray(value) && typeof value[0] === 'string') return value[0]
  return null
}

function allQueryValues(value: unknown): string[] {
  if (typeof value === 'string') return value ? [value] : []
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === 'string' && item.length > 0)
}

function uniquePositiveInts(values: string[]): number[] {
  return [
    ...new Set(values.map(Number).filter((value) => Number.isInteger(value) && value > 0)),
  ].sort((a, b) => a - b)
}

function isoDate(value: string | null): string {
  return value && ISO_DATE.test(value) ? value : ''
}

function isStatus(value: string): value is Exclude<SearchStatus, ''> {
  return value === 'todo' || value === 'done'
}

function isPriorityOp(value: string): value is SearchPriorityOp {
  return (PRIORITY_OPS as readonly string[]).includes(value)
}

function parsePriority(
  raw: string | null,
): Pick<SearchUrlState, 'priorityOp' | 'priorityBand' | 'priorityBandTo'> {
  const empty = {
    priorityOp: 'eq' as const,
    priorityBand: '' as const,
    priorityBandTo: '' as const,
  }
  if (!raw) return empty
  const dots = raw.indexOf('...')
  if (dots >= 0) {
    const from = raw.slice(0, dots)
    const to = raw.slice(dots + 3)
    if (isPriorityBand(from) && isPriorityBand(to)) {
      return { priorityOp: 'range', priorityBand: from, priorityBandTo: to }
    }
    return empty
  }
  const colon = raw.indexOf(':')
  if (colon < 0) return empty
  const op = raw.slice(0, colon)
  const band = raw.slice(colon + 1)
  if (isPriorityOp(op) && op !== 'range' && isPriorityBand(band)) {
    return { priorityOp: op, priorityBand: band, priorityBandTo: '' }
  }
  return empty
}

export function isFirstPartySearchKind(value: string): value is SearchKind {
  return (SEARCH_KINDS as readonly string[]).includes(value)
}

export function isPluginSearchKind(value: string): boolean {
  return PLUGIN_KIND.test(value)
}

export function isSearchKind(value: string): value is SearchUrlKind {
  return isFirstPartySearchKind(value) || isPluginSearchKind(value)
}

export function parseSearchQuery(query: Record<string, unknown>): SearchUrlState {
  const kinds = allQueryValues(query.kind).filter(isSearchKind)
  const uniqueKinds: SearchUrlKind[] = []
  const seen = new Set<string>()
  for (const kind of kinds) {
    if (seen.has(kind)) continue
    seen.add(kind)
    uniqueKinds.push(kind)
  }
  const tags: string[] = []
  const tagSeen = new Set<string>()
  for (const tag of allQueryValues(query.tag)) {
    const name = tag.trim()
    if (!name || tagSeen.has(name)) continue
    tagSeen.add(name)
    tags.push(name)
  }
  const statusRaw = firstQueryValue(query.status) ?? ''
  const statusesRaw = allQueryValues(query.statuses).filter(isStatus)
  const priorityBands = allQueryValues(query.priority_band).filter(isPriorityBand)
  return {
    q: (firstQueryValue(query.q) ?? '').trim(),
    kinds: uniqueKinds,
    calendarIds: uniquePositiveInts(allQueryValues(query.calendar)),
    tags,
    after: isoDate(firstQueryValue(query.after)),
    before: isoDate(firstQueryValue(query.before)),
    statuses: [
      ...new Set(statusesRaw.length > 0 ? statusesRaw : isStatus(statusRaw) ? [statusRaw] : []),
    ],
    priorityBands: [...new Set(priorityBands)],
    status: isStatus(statusRaw) ? statusRaw : '',
    ...parsePriority(firstQueryValue(query.priority)),
  }
}

/** 从/到是含端民用日，转成 API 半开区间 `[after 00:00, before+1 00:00)`。 */
export function searchRangeIso(
  after: string,
  before: string,
  timeZone: string,
): { start?: string; end?: string } {
  return {
    ...(after ? { start: dayBoundsIso(after, timeZone).start } : {}),
    ...(before ? { end: dayBoundsIso(before, timeZone).end } : {}),
  }
}

export function serializeSearchQuery(state: SearchUrlState): Record<string, string | string[]> {
  const query: Record<string, string | string[]> = {}
  if (state.q) query.q = state.q
  if (state.calendarIds.length > 0) query.calendar = state.calendarIds.map(String)
  if (shouldSerializeKinds(state.kinds)) {
    query.kind = [...state.kinds]
  }
  if (state.tags.length > 0) query.tag = [...state.tags]
  if (state.after) query.after = state.after
  if (state.before) query.before = state.before
  if (state.statuses.length === 1) query.status = state.statuses[0]!
  else if (state.statuses.length > 1) query.statuses = [...state.statuses]
  if (state.priorityBands.length > 0) query.priority_band = [...state.priorityBands]
  else if (state.priorityOp === 'range' && state.priorityBand && state.priorityBandTo) {
    query.priority = `${state.priorityBand}...${state.priorityBandTo}`
  } else if (state.priorityBand && state.priorityOp !== 'range') {
    query.priority = `${state.priorityOp}:${state.priorityBand}`
  }
  return query
}

function shouldSerializeKinds(kinds: readonly string[]): boolean {
  if (kinds.length === 0) return false
  if (kinds.some(isPluginSearchKind)) return true
  return kinds.length < SEARCH_KINDS.length
}
