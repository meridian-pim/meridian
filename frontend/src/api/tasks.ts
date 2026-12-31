import { api } from '@/api/client'
import type { Page } from '@/api/client'
import type { components, operations } from '@/api/generated/schema'

export type TaskOccurrenceOut = components['schemas']['TaskOccurrenceOut']
export type TaskOut = components['schemas']['TaskOut']
export type TaskCreateIn = components['schemas']['TaskCreateIn']
export type TaskPatchIn = components['schemas']['TaskPatchIn']
export type CalendarWriteOut = components['schemas']['CalendarWriteOut']
export type RecurrenceSplitOut = components['schemas']['RecurrenceSplitOut']
export type ResourceWriteOut = components['schemas']['ResourceWriteOut']
export type RecurrenceScope = components['schemas']['RecurrenceScopeIn']
export type ResourceAckOut = components['schemas']['ResourceAckOut']
export type AlarmComplexity = components['schemas']['AlarmComplexityOut']
export type TaskListPage = components['schemas']['PageOut_TaskOccurrenceOut_']
export type TaskListQuery = NonNullable<
  operations['list_tasks_api_v1_tasks_get']['parameters']['query']
>
export type OverlayClearIn = components['schemas']['OverlayClearIn']

export function isRecurrenceSplit(body: CalendarWriteOut): body is RecurrenceSplitOut {
  return (
    typeof body === 'object' &&
    body !== null &&
    'original' in body &&
    'created' in body &&
    typeof (body as RecurrenceSplitOut).original === 'object'
  )
}

export function fetchTasks(
  query: TaskListQuery,
  signal?: AbortSignal,
  networkOnly = false,
  options: { offlineTaskWindow?: boolean } = {},
): Promise<Page<TaskOccurrenceOut>> {
  return api
    .get<TaskListPage>('/tasks', {
      query,
      signal,
      networkOnly: networkOnly || !!query.project_id,
      offlineTaskWindow: options.offlineTaskWindow,
    })
    .then((page) => ({
      items: page.items,
      next_cursor: page.next_cursor ?? null,
    }))
}

export function taskResourcePath(id: string | number): string {
  return `/tasks/${encodeURIComponent(String(id))}`
}

export function fetchTask(
  id: string | number,
  signal?: AbortSignal,
  networkOnly = false,
): Promise<TaskOut> {
  return api.get<TaskOut>(taskResourcePath(id), { signal, networkOnly })
}

export function createTask(body: TaskCreateIn): Promise<ResourceWriteOut> {
  return api.post<ResourceWriteOut>('/tasks', body)
}

export function patchTask(
  id: string | number,
  body: TaskPatchIn,
  etag?: string | null,
): Promise<CalendarWriteOut> {
  return api.patch<CalendarWriteOut>(taskResourcePath(id), body, { ifMatch: etag ?? undefined })
}

export function deleteTask(
  id: string | number,
  options: { scope?: RecurrenceScope; recurrenceId?: string | null; etag?: string | null } = {},
): Promise<ResourceWriteOut | undefined> {
  return api.delete<ResourceWriteOut | undefined>(taskResourcePath(id), {
    query: {
      scope: options.scope,
      recurrence_id: options.recurrenceId,
    },
    ifMatch: options.etag ?? undefined,
  })
}

export function completeTask(
  id: string | number,
  options: { scope?: RecurrenceScope; recurrenceId?: string | null; etag?: string | null } = {},
): Promise<CalendarWriteOut> {
  return api.post<CalendarWriteOut>(`${taskResourcePath(id)}/complete`, undefined, {
    query: {
      scope: options.scope,
      recurrence_id: options.recurrenceId,
    },
    ifMatch: options.etag ?? undefined,
  })
}

export function restoreTaskFromTrash(id: string | number): Promise<ResourceAckOut> {
  return api.post<ResourceAckOut>(`/trash/task/${encodeURIComponent(String(id))}/restore`)
}

export function clearTaskOverlay(id: string | number, body?: OverlayClearIn | null): Promise<void> {
  return api.post<void>(`${taskResourcePath(id)}/overlay/clear`, body ?? null)
}

export type TaskOrganization = components['schemas']['TaskOrganizationOut']
export type TaskLink = components['schemas']['TaskLinkOut']
export type TaskLinkPatch = components['schemas']['TaskLinkIn']

export function fetchTaskOrganization(signal?: AbortSignal) {
  return api.get<TaskOrganization>('/tasks/organization', { signal, networkOnly: true })
}

export function createTaskProject(name: string) {
  return api.post<components['schemas']['ProjectOut']>('/tasks/projects', { name })
}

export function organizeTask(id: number, changes: components['schemas']['TaskLinkUpdateIn']) {
  return api.patch<void>(`${taskResourcePath(id)}/organization`, changes)
}
