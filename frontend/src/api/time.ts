import { api, type Page } from '@/api/client'
import type { components, operations } from '@/api/generated/schema'

export type GoalPolarity = NonNullable<components['schemas']['TimeRecordOut']['goal_polarity']>
export type CalendarTimeRecordOut = components['schemas']['CalendarTimeRecordOut']
export type TimeRecordOut = components['schemas']['TimeRecordOut']
export type TimeRecordCreateIn = components['schemas']['TimeRecordCreateIn']
export type TimeRecordPatchIn = components['schemas']['TimeRecordPatchIn']
export type TimeRecordSummaryOut = components['schemas']['TimeRecordSummaryOut']
export type TimeRecordListQuery = NonNullable<
  operations['list_time_records_api_v1_time_records_get']['parameters']['query']
>

export async function fetchCalendarRecords(
  window: { start: string; end: string; include_hidden: boolean; project_id?: number },
  signal?: AbortSignal,
): Promise<CalendarTimeRecordOut[]> {
  const items: CalendarTimeRecordOut[] = []
  let cursor: string | undefined
  do {
    const page = await api.get<Page<CalendarTimeRecordOut>>('/time-records/calendar', {
      query: { ...window, cursor, limit: 200 },
      networkOnly: !!window.project_id,
      signal,
    })
    items.push(...page.items)
    // 先在服务端核对来源再返回，空页也可能还有下一页。
    cursor = page.next_cursor ?? undefined
  } while (cursor)
  return items
}

export async function fetchTimeRecords(
  query: TimeRecordListQuery,
  signal?: AbortSignal,
  networkOnly = false,
): Promise<TimeRecordOut[]> {
  const items: TimeRecordOut[] = []
  let cursor: string | undefined
  for (;;) {
    const page = await api.get<Page<TimeRecordOut>>('/time-records', {
      query: { ...query, cursor, limit: query.limit ?? 200 },
      signal,
      networkOnly: networkOnly || !!query.project_id,
    })
    items.push(...page.items)
    if (!page.next_cursor) return items
    cursor = page.next_cursor
  }
}

export function fetchRunningTimeRecords(signal?: AbortSignal): Promise<TimeRecordOut[]> {
  return api.get<TimeRecordOut[]>('/time-records/running', { signal })
}

export function fetchTimeRecord(id: number, signal?: AbortSignal): Promise<TimeRecordOut> {
  return api.get<TimeRecordOut>(`/time-records/${id}`, { signal })
}

export function fetchTimeRecordSummary(
  query: { start: string; end: string; project_id?: number },
  signal?: AbortSignal,
): Promise<TimeRecordSummaryOut> {
  return api.get<TimeRecordSummaryOut>('/time-records/summary', {
    query,
    signal,
    networkOnly: !!query.project_id,
  })
}

export function createTimeRecord(body: TimeRecordCreateIn): Promise<TimeRecordOut> {
  return api.post<TimeRecordOut>('/time-records', body)
}

export function patchTimeRecord(id: number, body: TimeRecordPatchIn): Promise<TimeRecordOut> {
  return api.patch<TimeRecordOut>(`/time-records/${id}`, body)
}

export function deleteTimeRecord(id: number, timer_version?: number): Promise<void> {
  return api.delete<void>(`/time-records/${id}`, { query: { timer_version } })
}

export type TimerAction = components['schemas']['TimerActionIn']

export function fetchPausedTimeRecords(signal?: AbortSignal) {
  return api.get<TimeRecordOut[]>('/time-records/paused', { signal, networkOnly: true })
}

export function applyTimerAction(row: TimeRecordOut, body: Omit<TimerAction, 'version'>) {
  if (!row.timer_version) throw new Error('Missing timer version')
  return api.post<TimeRecordOut>(`/time-records/${row.id}/actions`, {
    ...body,
    version: row.timer_version,
  })
}

export type TimerConflict = components['schemas']['TimerConflictOut']
export type TimerDecision = components['schemas']['TimerDecisionIn']['decision']

export function fetchTimerConflicts(after: string, resolved: boolean, signal: AbortSignal) {
  return api.get<components['schemas']['TimerConflictsOut']>('/time-records/conflicts', {
    query: { after, resolved },
    signal,
    networkOnly: true,
  })
}

export function decideTimerConflict(row: TimerConflict, decision: TimerDecision) {
  return api.post<components['schemas']['TimerResolutionOut']>(
    `/time-records/conflicts/${row.id}`,
    { decision, revision: row.revision },
    { signal: AbortSignal.timeout(20000) },
  )
}

export type LinkedTimer = components['schemas']['LinkedTimerOut']
export type LinkedAction = components['schemas']['LinkedTimerAction']['action']

export function fetchLinkedTimer(signal: AbortSignal) {
  return api.get<LinkedTimer | null>('/time-records/linked-timer', { signal, networkOnly: true })
}

export function changeLinkedTimer(row: LinkedTimer, action: LinkedAction, op_id: string) {
  const body: components['schemas']['LinkedTimerAction'] = {
    action,
    op_id,
    expected_version: row.version,
    holder: row.holder,
    peer_id: row.peer_id,
    plugin_id: row.plugin_id,
    link_id: row.link_id,
    resource_id: row.resource_id,
  }
  return api.post<components['schemas']['LinkedTimerReceipt']>('/time-records/linked-timer', body, {
    signal: AbortSignal.timeout(20000),
  })
}
