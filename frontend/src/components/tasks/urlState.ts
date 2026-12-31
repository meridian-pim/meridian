import { isPriorityBand, PRIORITY_BANDS, type PriorityBand } from '@/components/tasks/priority'

export const TASK_VIEWS = ['today', 'upcoming', 'all', 'completed'] as const

export type TaskView = (typeof TASK_VIEWS)[number]

export interface TaskUrlState {
  view: TaskView
  projectId?: number
  calendarIds: number[]
  tags: string[]
  priorities: PriorityBand[]
  overdue: boolean
  q: string
  startAfter: string
  startBefore: string
  dueAfter: string
  dueBefore: string
  taskId: number | string | null
  recurrenceId: string | null
  focusQuickAdd: boolean
}

const VIEWS = new Set<string>(TASK_VIEWS)

function firstQueryValue(value: unknown): string | null {
  if (typeof value === 'string') return value
  if (Array.isArray(value) && typeof value[0] === 'string') return value[0]
  return null
}

export function allQueryValues(value: unknown): string[] {
  if (typeof value === 'string') return value ? [value] : []
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === 'string' && item.length > 0)
}

function parsePositiveInt(raw: string): number | null {
  const n = Number(raw)
  if (!Number.isInteger(n) || n <= 0) return null
  return n
}

function parseTaskId(raw: string | null): number | string | null {
  if (raw == null || raw === '') return null
  return parsePositiveInt(raw) ?? raw
}

function uniqueSortedInts(values: string[]): number[] {
  const seen = new Set<number>()
  const out: number[] = []
  for (const raw of values) {
    const n = parsePositiveInt(raw)
    if (n == null || seen.has(n)) continue
    seen.add(n)
    out.push(n)
  }
  return out.sort((a, b) => a - b)
}

function uniqueSortedTags(values: string[]): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  for (const raw of values) {
    const tag = raw.trim()
    if (!tag || seen.has(tag)) continue
    seen.add(tag)
    out.push(tag)
  }
  return out.sort((a, b) => a.localeCompare(b))
}

function uniqueSortedPriorities(values: string[]): PriorityBand[] {
  const wanted = new Set<PriorityBand>()
  for (const raw of values) {
    if (isPriorityBand(raw)) wanted.add(raw)
  }
  return PRIORITY_BANDS.filter((band) => wanted.has(band))
}

export function parseTaskSearch(query: Record<string, unknown>): TaskUrlState {
  const viewRaw = firstQueryValue(query.view)
  const overdueRaw = firstQueryValue(query.overdue)
  const newRaw = firstQueryValue(query.new)
  const project = parsePositiveInt(firstQueryValue(query.project) ?? '')
  return {
    ...(project && Number.isSafeInteger(project) ? { projectId: project } : {}),
    view: viewRaw && VIEWS.has(viewRaw) ? (viewRaw as TaskView) : 'all',
    calendarIds: uniqueSortedInts(allQueryValues(query.calendar)),
    tags: uniqueSortedTags(allQueryValues(query.tag)),
    priorities: uniqueSortedPriorities(allQueryValues(query.priority)),
    overdue: overdueRaw === '1' || overdueRaw === 'true',
    q: firstQueryValue(query.q)?.trim() ?? '',
    startAfter: parseDateValue(firstQueryValue(query.start_after)),
    startBefore: parseDateValue(firstQueryValue(query.start_before)),
    dueAfter: parseDateValue(firstQueryValue(query.due_after)),
    dueBefore: parseDateValue(firstQueryValue(query.due_before)),
    taskId: parseTaskId(firstQueryValue(query.id)),
    recurrenceId: firstQueryValue(query.rid) || null,
    focusQuickAdd: newRaw === '1',
  }
}

export function serializeTaskSearch(state: TaskUrlState): Record<string, string | string[]> {
  const query: Record<string, string | string[]> = { view: state.view }
  if (state.projectId) query.project = String(state.projectId)
  if (state.calendarIds.length > 0) {
    query.calendar = uniqueSortedInts(state.calendarIds.map(String)).map(String)
  }
  if (state.tags.length > 0) query.tag = uniqueSortedTags(state.tags)
  if (state.priorities.length > 0) query.priority = uniqueSortedPriorities(state.priorities)
  if (state.overdue) query.overdue = '1'
  if (state.q) query.q = state.q
  if (state.startAfter) query.start_after = state.startAfter
  if (state.startBefore) query.start_before = state.startBefore
  if (state.dueAfter) query.due_after = state.dueAfter
  if (state.dueBefore) query.due_before = state.dueBefore
  if (state.taskId != null) query.id = String(state.taskId)
  if (state.recurrenceId) query.rid = state.recurrenceId
  return query
}

export function taskListFilters(
  state: Pick<
    TaskUrlState,
    | 'calendarIds'
    | 'tags'
    | 'priorities'
    | 'overdue'
    | 'q'
    | 'startAfter'
    | 'startBefore'
    | 'dueAfter'
    | 'dueBefore'
  >,
): {
  calendars?: number[]
  tags?: string[]
  priority?: PriorityBand[]
  overdue?: boolean
  q?: string
  start_after?: string
  start_before?: string
  due_after?: string
  due_before?: string
} {
  return {
    ...(state.calendarIds.length > 0 ? { calendars: [...state.calendarIds] } : {}),
    ...(state.tags.length > 0 ? { tags: [...state.tags] } : {}),
    ...(state.priorities.length > 0 ? { priority: [...state.priorities] } : {}),
    ...(state.overdue ? { overdue: true } : {}),
    ...(state.q ? { q: state.q } : {}),
    ...(state.startAfter ? { start_after: state.startAfter } : {}),
    ...(state.startBefore ? { start_before: state.startBefore } : {}),
    ...(state.dueAfter ? { due_after: state.dueAfter } : {}),
    ...(state.dueBefore ? { due_before: state.dueBefore } : {}),
  }
}

/** 列表请求的筛选字段。空选择省略参数，由服务端过滤，不要再对已取页做 .filter()。 */
export function taskApiQuery(state: TaskUrlState): {
  view: TaskView
  project_id?: number
  calendars?: number[]
  tags_any?: string[]
  priority?: PriorityBand[]
  q?: string
  start_after?: string
  start_before?: string
  due_after?: string
  due_before?: string
} {
  return {
    view: state.view,
    ...(state.projectId ? { project_id: state.projectId } : {}),
    ...(state.calendarIds.length > 0 ? { calendars: [...state.calendarIds] } : {}),
    ...(state.tags.length > 0 ? { tags_any: [...state.tags] } : {}),
    ...(state.priorities.length > 0 ? { priority: [...state.priorities] } : {}),
    ...(state.q ? { q: state.q } : {}),
    ...(state.startAfter ? { start_after: state.startAfter } : {}),
    ...(state.startBefore ? { start_before: state.startBefore } : {}),
    ...(state.dueAfter ? { due_after: state.dueAfter } : {}),
    ...(state.dueBefore ? { due_before: state.dueBefore } : {}),
  }
}

function parseDateValue(value: string | null): string {
  return value && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : ''
}
